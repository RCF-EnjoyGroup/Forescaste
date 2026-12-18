"""openspec speed-up-feature-building: la optimización no cambia ningún valor."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.features.holidays import HolidayCalendar, build_holiday_calendar
from src.forecasting import core


def _sin_memo(cal: HolidayCalendar, d) -> tuple[float, object]:
    d = pd.Timestamp(d).normalize()
    dist = float(abs((cal.dates - d).days).min())
    return dist, cal._window_key_uncached(d)


def test_memos_del_calendario_coinciden_con_el_calculo_directo():
    cal = build_holiday_calendar(range(2025, 2027), ("CR", "US"), 4)
    for d in pd.date_range("2025-01-01", "2026-12-31", freq="5D"):
        for _ in range(2):  # segunda vuelta sale del memo
            dist, key = _sin_memo(cal, d)
            assert cal.days_to_nearest(d) == dist
            assert cal.window_key(d) == key


def _panel_sintetico(n_dias: int = 500, leads=(1, 3, 7, 14, 30, 60, 90)):
    rng = np.random.default_rng(0)
    fechas = pd.date_range("2025-01-01", periods=n_dias, freq="D")
    rn = rng.integers(20, 120, size=n_dias).astype(float)
    rn[rng.choice(n_dias, 10, replace=False)] = np.nan  # huecos en la serie
    dem = pd.DataFrame({"property": "P", "stay_date": fechas, "room_nights": rn})
    dem = dem.dropna()
    filas = []
    for d, r in zip(dem["stay_date"], dem["room_nights"]):
        for lead in leads:
            filas.append({
                "property": "P", "stay_date": d,
                "snapshot_date": d - pd.Timedelta(days=lead), "lead_days": lead,
                "pickup_rn": float(r) * (1 - lead / 120),
            })
    return dem, pd.DataFrame(filas)


def test_fit_ml_entrena_con_las_mismas_filas_que_el_calculo_por_fila(monkeypatch):
    dem, pick = _panel_sintetico()
    cal = build_holiday_calendar(range(2025, 2027), ("CR", "US"), 4)
    c = pd.Timestamp("2026-03-01")

    capturado: dict[str, pd.DataFrame] = {}

    class Espia:
        def fit(self, df, target, feats):
            capturado["df"] = df.copy()
            return self

    core._fit_ml(lambda: Espia(), dem, pick, c, 90, "P", "espia", cal)
    optimizado = capturado["df"]

    # referencia: la construcción original, fila por fila
    grid, vals = core._daily_values(dem, c)
    panel = core._booked_training_panel(pick, dem, c, 90)
    pos = {d: i for i, d in enumerate(grid)}
    ref = []
    for stay, lead, booked in panel.itertuples(index=False):
        t = pos.get(pd.Timestamp(stay))
        if t is None or np.isnan(vals[t]):
            continue
        row = core._ml_row(vals, t, pd.Timestamp(stay), float(booked), cal, lead=float(lead))
        row["room_nights"] = float(vals[t])
        ref.append(row)
    ref_df = pd.DataFrame(ref)

    assert len(optimizado) == len(ref_df) > 0
    pd.testing.assert_frame_equal(
        optimizado[ref_df.columns].reset_index(drop=True), ref_df, check_exact=True
    )
