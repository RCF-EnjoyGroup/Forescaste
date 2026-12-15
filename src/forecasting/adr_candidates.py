"""Candidatos de ADR con calendario (cambio model-adr-revenue, sección 7).

El spec ``adr-modeling`` exige candidatos de ADR con features de calendario y
pickup. Los modelos de serie temporal (seasonal_naive/ets/sarimax) no ven el
calendario de feriados y aplanan los picos de temporada alta (fin de año,
Semana Santa). Estos dos candidatos usan el MISMO calendario compartido de la
corrida (``features.holidays.HolidayCalendar``):

- ``adr_ly_trend``: ADR del año previo alineado por calendario × tendencia
  reciente as-of. Sin pickup.
- ``adr_gbm``: GBM directo (no recursivo) sobre el ADR relativo al nivel
  as-of, con calendario, ADR del año previo alineado y pickup (RN en libros y
  lead).

Solo entran al benchmark y al forecast de ADR; el benchmark de RN no los ve.
Todo es as-of: ninguna feature usa ADR posterior al corte (o al snapshot de
la fila de entrenamiento).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

ADR_CANDIDATE_MODELS = ["adr_ly_trend", "adr_gbm"]

LY_DAYS = 364            # mismo día de semana del año previo
TREND_WINDOW = 56        # días as-of para la tendencia YoY
TREND_MIN_PAIRS = 20
TREND_CLIP = (0.80, 1.25)
LEVEL_WINDOW = 28        # nivel as-of (media de ADR)
GBM_LEADS = (1, 7, 14, 30, 60, 90)
GBM_TRAIN_DAYS = 730
GBM_MIN_ROWS = 120
GBM_FEATURES_CAL = [
    "day_of_week", "is_weekend", "month", "day_of_year",
    "days_to_nearest_holiday", "in_holiday_window", "ly_ratio", "trend",
]
GBM_FEATURES_PICKUP = ["lead_days", "current_booked_rn"]


# --------------------------------------------------------------------------
# alineación del año previo por calendario
# --------------------------------------------------------------------------

_CAL_INDEX: dict[int, tuple] = {}
_LY_CACHE: dict[tuple[int, pd.Timestamp], pd.Timestamp] = {}


def _calendar_index(calendar: Any) -> tuple[dict, dict]:
    """(fecha → (clave, inicio de bloque), clave → inicios de bloque ordenados)."""
    cid = id(calendar)
    hit = _CAL_INDEX.get(cid)
    if hit is not None and hit[2] is calendar:
        return hit[0], hit[1]
    by_date: dict = {}
    starts: dict[str, list] = {}
    prev_d, prev_k, start = None, None, None
    for d, k in calendar.windows.sort_index().items():
        if k is None or pd.isna(k):
            prev_d, prev_k = None, None
            continue
        d, k = pd.Timestamp(d).normalize(), str(k)
        if prev_d is None or k != prev_k or (d - prev_d).days != 1:
            start = d
            starts.setdefault(k, []).append(d)
        by_date[d] = (k, start)
        prev_d, prev_k = d, k
    _CAL_INDEX[cid] = (by_date, starts, calendar)
    return by_date, starts


def ly_date(d: pd.Timestamp, calendar: Any = None) -> pd.Timestamp:
    """Fecha análoga del año previo.

    Por defecto ``d − 364`` (mismo día de semana). Si ``d`` cae en una
    ventana de feriado, se usa la misma posición dentro de la ventana del
    mismo feriado del año previo: cubre feriados movibles (Semana Santa se
    mueve hasta 5 semanas entre años).
    """
    d = pd.Timestamp(d).normalize()
    default = d - pd.Timedelta(days=LY_DAYS)
    if calendar is None or len(getattr(calendar, "windows", [])) == 0:
        return default
    ck = (id(calendar), d)
    hit = _LY_CACHE.get(ck)
    if hit is not None:
        return hit
    by_date, starts = _calendar_index(calendar)
    out = default
    info = by_date.get(d)
    if info is not None:
        key, start = info
        offset = (d - start).days
        lo, hi = d - pd.Timedelta(days=400), d - pd.Timedelta(days=330)
        prev = [b for b in starts.get(key, []) if lo <= b <= hi]
        if prev:
            out = prev[0] + pd.Timedelta(days=offset)
    _LY_CACHE[ck] = out
    return out


def _in_window(calendar: Any, d: pd.Timestamp) -> float:
    if calendar is None or len(getattr(calendar, "windows", [])) == 0:
        return 0.0
    by_date, _ = _calendar_index(calendar)
    return 1.0 if pd.Timestamp(d).normalize() in by_date else 0.0


def _series(dem_p: pd.DataFrame, c: pd.Timestamp) -> pd.Series:
    s = (
        dem_p.loc[dem_p["stay_date"] <= c]
        .groupby("stay_date")["room_nights"].mean()
        .sort_index()
    )
    s = s[np.isfinite(s.to_numpy(dtype=float)) & (s > 0)]
    return s


class _Prep:
    """Serie diaria as-of con ADR del año previo, nivel y tendencia
    precalculados (vectorizado: el GBM entrena miles de filas)."""

    def __init__(self, s: pd.Series, calendar: Any = None):
        self.calendar = calendar
        self.start = pd.Timestamp(s.index.min())
        self.end = pd.Timestamp(s.index.max())
        grid = pd.date_range(self.start, self.end, freq="D")
        self.grid = grid
        self.vals = s.reindex(grid).to_numpy(dtype=float)
        lyv = self.ly_values(grid)
        self.level = (
            pd.Series(self.vals).rolling(LEVEL_WINDOW, min_periods=1).mean().to_numpy()
        )
        ok = np.isfinite(self.vals) & np.isfinite(lyv) & (lyv > 0)
        num = pd.Series(np.where(ok, self.vals, 0.0)).rolling(TREND_WINDOW, min_periods=1).sum()
        den = pd.Series(np.where(ok, lyv, 0.0)).rolling(TREND_WINDOW, min_periods=1).sum()
        cnt = pd.Series(ok.astype(float)).rolling(TREND_WINDOW, min_periods=1).sum()
        tr = np.where((cnt >= TREND_MIN_PAIRS) & (den > 0), num / den.replace(0, np.nan), np.nan)
        self.trend = np.clip(tr, *TREND_CLIP)
        dow = grid.day_of_week.to_numpy()
        self._dow = dow

    def _pos(self, dates) -> np.ndarray:
        return (pd.DatetimeIndex(dates) - self.start).days.to_numpy()

    def val_at(self, dates) -> np.ndarray:
        pos = self._pos(dates)
        out = np.full(len(pos), np.nan)
        ok = (pos >= 0) & (pos < len(self.vals))
        out[ok] = self.vals[pos[ok]]
        return out

    def ly_values(self, dates) -> np.ndarray:
        """ADR del año previo alineado; fuera de ventana de feriado se suaviza
        con el mismo día de semana ±1 semana."""
        dates = pd.DatetimeIndex(dates)
        ly = pd.DatetimeIndex([ly_date(d, self.calendar) for d in dates])
        win = np.asarray([_in_window(self.calendar, d) for d in dates], dtype=bool)
        v0 = self.val_at(ly)
        vm = self.val_at(ly - pd.Timedelta(days=7))
        vp = self.val_at(ly + pd.Timedelta(days=7))
        stack = np.vstack([vm, v0, vp])
        n = np.isfinite(stack).sum(axis=0)
        smooth = np.where(n > 0, np.nansum(stack, axis=0) / np.maximum(n, 1), np.nan)
        return np.where(win, v0, smooth)

    def at(self, arr: np.ndarray, asof) -> np.ndarray:
        pos = np.clip(self._pos(pd.DatetimeIndex(np.atleast_1d(asof))), -1, len(arr) - 1)
        out = np.where(pos >= 0, arr[np.maximum(pos, 0)], np.nan)
        return out

    def dow_factor(self, asof: pd.Timestamp, dates) -> np.ndarray:
        pos = int(self._pos([asof])[0])
        lo = max(0, pos - 83)
        w = self.vals[lo:pos + 1]
        dw = self._dow[lo:pos + 1]
        ok = np.isfinite(w)
        if ok.sum() < 21:
            return np.ones(len(dates))
        m = float(np.mean(w[ok]))
        out = []
        for d in pd.DatetimeIndex(dates):
            sel = ok & (dw == d.day_of_week)
            out.append(float(np.mean(w[sel]) / m) if sel.any() and m > 0 else 1.0)
        return np.asarray(out)


# --------------------------------------------------------------------------
# adr_ly_trend
# --------------------------------------------------------------------------

@dataclass
class LyTrendADR:
    prep: _Prep
    cutoff: pd.Timestamp
    trend: float = float("nan")
    level: float = float("nan")

    def predict(self, dates: pd.DatetimeIndex, booked: pd.Series | None = None) -> np.ndarray:
        dates = pd.DatetimeIndex(dates)
        lyv = self.prep.ly_values(dates)
        # as-of: el año previo debe ser anterior al corte (leads < ~357 d)
        ly_ok = (dates - self.cutoff).days < LY_DAYS - 7
        fallback = self.level * self.prep.dow_factor(self.cutoff, dates)
        if np.isfinite(self.trend):
            out = np.where(np.isfinite(lyv) & ly_ok, lyv * self.trend, fallback)
        else:
            out = fallback
        return np.maximum(np.nan_to_num(out, nan=self.level), 0.0)


def fit_ly_trend(dem_p: pd.DataFrame, c: pd.Timestamp, calendar: Any = None):
    s = _series(dem_p, c)
    if len(s) < 30:
        return None, (float(s.mean()) if len(s) else 0.0)
    prep = _Prep(s, calendar)
    c = pd.Timestamp(c)
    m = LyTrendADR(prep=prep, cutoff=c)
    m.trend = float(prep.at(prep.trend, c)[0])
    m.level = float(prep.at(prep.level, c)[0])
    return m, m.level


# --------------------------------------------------------------------------
# adr_gbm
# --------------------------------------------------------------------------

def _features(prep: _Prep, dates: pd.DatetimeIndex, asof: pd.DatetimeIndex,
              lead: np.ndarray, booked: np.ndarray) -> tuple[pd.DataFrame, np.ndarray]:
    level = prep.at(prep.level, asof)
    trend = prep.at(prep.trend, asof)
    lyv = prep.ly_values(dates)
    cal = prep.calendar
    X = pd.DataFrame({
        "day_of_week": dates.day_of_week.to_numpy(dtype=float),
        "is_weekend": (dates.day_of_week >= 5).astype(float),
        "month": dates.month.to_numpy(dtype=float),
        "day_of_year": dates.day_of_year.to_numpy(dtype=float),
        "days_to_nearest_holiday": (
            [cal.days_to_nearest(d) for d in dates] if cal is not None
            else np.full(len(dates), np.nan)
        ),
        "in_holiday_window": [_in_window(cal, d) for d in dates],
        "ly_ratio": lyv / level,
        "trend": trend,
        "lead_days": lead.astype(float),
        "current_booked_rn": booked.astype(float),
    })
    return X, level


def _booked_map(pick_p: pd.DataFrame | None, c: pd.Timestamp) -> pd.Series:
    if pick_p is None or pick_p.empty or "snapshot_date" not in pick_p:
        return pd.Series(dtype=float)
    col = "pickup_rn" if "pickup_rn" in pick_p.columns else (
        "rooms_booked" if "rooms_booked" in pick_p.columns else None
    )
    if col is None:
        return pd.Series(dtype=float)
    pk = pick_p.loc[(pick_p["snapshot_date"] <= c) & pick_p["lead_days"].isin(GBM_LEADS)]
    if pk.empty:
        return pd.Series(dtype=float)
    return pk.groupby(["stay_date", "lead_days"])[col].sum()


@dataclass
class GbmADR:
    prep: _Prep
    cutoff: pd.Timestamp
    use_pickup: bool = True
    model: Any = None
    features: list[str] = field(default_factory=list)
    level: float = float("nan")

    def predict(self, dates: pd.DatetimeIndex, booked: pd.Series | None = None) -> np.ndarray:
        dates = pd.DatetimeIndex(dates)
        b = (
            pd.to_numeric(pd.Series(booked), errors="coerce").to_numpy(dtype=float)
            if booked is not None and len(booked) == len(dates)
            else np.full(len(dates), np.nan)
        )
        asof = pd.DatetimeIndex([self.cutoff] * len(dates))
        X, level = _features(self.prep, dates, asof,
                             (dates - self.cutoff).days.to_numpy(), b)
        ratio = self.model.predict(X)
        out = np.where(np.isfinite(level), ratio * level, self.level)
        return np.maximum(np.nan_to_num(out, nan=self.level), 0.0)


def fit_gbm(dem_p: pd.DataFrame, pick_p: pd.DataFrame | None, c: pd.Timestamp,
            calendar: Any = None, use_pickup: bool = True):
    from src.models.candidates import LightGBMModel

    c = pd.Timestamp(c)
    s = _series(dem_p, c)
    if len(s) < 60:
        return None, (float(s.mean()) if len(s) else 0.0)
    prep = _Prep(s, calendar)
    level_c = float(prep.at(prep.level, c)[0])
    stays = s.loc[s.index > c - pd.Timedelta(days=GBM_TRAIN_DAYS)]
    d_rep = np.repeat(stays.index.to_numpy(), len(GBM_LEADS))
    leads = np.tile(np.asarray(GBM_LEADS), len(stays))
    dates = pd.DatetimeIndex(d_rep)
    asof = dates - pd.to_timedelta(leads, unit="D")
    keep = asof >= prep.start + pd.Timedelta(days=LEVEL_WINDOW)
    dates, asof, leads = dates[keep], asof[keep], leads[keep]
    target_adr = np.repeat(stays.to_numpy(dtype=float), len(GBM_LEADS))[keep]
    if use_pickup:
        bm = _booked_map(pick_p, c)
        booked = (
            bm.reindex(pd.MultiIndex.from_arrays([dates, leads])).to_numpy(dtype=float)
            if len(bm) else np.full(len(dates), np.nan)
        )
    else:
        booked = np.full(len(dates), np.nan)
    X, level = _features(prep, dates, asof, leads, booked)
    ok = np.isfinite(level) & (level > 0)
    if ok.sum() < GBM_MIN_ROWS:
        return None, level_c
    X = X.loc[ok].reset_index(drop=True)
    X["target"] = target_adr[ok] / level[ok]
    feats = GBM_FEATURES_CAL + (GBM_FEATURES_PICKUP if use_pickup else ["lead_days"])
    model = LightGBMModel(params={
        "objective": "regression", "metric": "mae", "verbose": -1,
        "n_estimators": 300, "learning_rate": 0.05, "num_leaves": 15,
        "min_child_samples": 20, "n_jobs": 1,
    })
    model.fit(X, "target", feats)
    return GbmADR(prep=prep, cutoff=c, use_pickup=use_pickup, model=model,
                  features=feats, level=level_c), level_c
