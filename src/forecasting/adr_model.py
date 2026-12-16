"""Forecast de ADR con mezcla tarifaria (cambio model-adr-revenue).

Cuando existe el export `rate_mix.csv`, el ADR se pronostica por `ratecode`
con series de precio propias y se agrega con pesos de mezcla recientes
(as-of). Sin la fuente, cae al ADR de propiedad por serie temporal.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from src.config import load_config
from src.forecasting.core import fit_candidate, predict_candidate


def load_rate_mix(path: str | Path | None) -> pd.DataFrame | None:
    if not path:
        return None
    p = Path(path)
    if not p.exists():
        return None
    df = pd.read_csv(p)
    need = {"property", "stay_date", "ratecode", "rooms_sold", "room_revenue"}
    if not need <= set(df.columns):
        return None
    df["stay_date"] = pd.to_datetime(df["stay_date"], errors="coerce")
    df = df.dropna(subset=["stay_date"]).copy()
    df["ratecode"] = df["ratecode"].astype(str).str.strip()
    df["rooms_sold"] = pd.to_numeric(df["rooms_sold"], errors="coerce").fillna(0.0)
    df["room_revenue"] = pd.to_numeric(df["room_revenue"], errors="coerce").fillna(0.0)
    return df


def build_adr_forecast(
    adr_property: pd.DataFrame,
    pick: pd.DataFrame,
    rate_mix: pd.DataFrame | None,
    cutoff: pd.Timestamp,
    horizon: int,
    curve_params: dict | None = None,
    holiday_calendar=None,
    model_by_property: dict[str, str] | str = "seasonal_naive",
    min_obs: int = 10,
    mix_window_days: int = 56,
    high_season_keys: list[str] | None = None,
    high_season_mode: str | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Devuelve (property/stay_date/adr_forecast/adr_model_name, reporte).

    ``rate_mix`` debe estar recortado a fechas ≤ cutoff. Si no trae datos
    suficientes para una propiedad, esa propiedad usa el ADR agregado.

    Temporada alta (``high_season_keys`` + ``high_season_mode``): la mezcla
    reciente (últimos ``mix_window_days``) es la de temporada baja y aplana el
    pico. En las fechas cuya ventana de feriado tiene clave en
    ``high_season_keys``:

    - ``"property"``: se usa la serie de ADR de la propiedad (su año previo ya
      trae la mezcla del pico) en lugar de la composición por tarifa;
    - ``"ly_mix"``: los pesos de tarifa salen de las ventas del año previo en
      las fechas análogas (``adr_candidates.ly_date``), no de la mezcla reciente.

    Sin modo (default) el comportamiento es el anterior bit a bit.
    """
    dates = pd.date_range(
        pd.Timestamp(cutoff) + pd.Timedelta(days=1), periods=horizon, freq="D"
    )
    parts: list[pd.DataFrame] = []
    used: list[str] = []
    hs_mode = str(high_season_mode or "").lower() or None
    hs_keys = {str(k) for k in (high_season_keys or [])}
    hs_mask = np.zeros(len(dates), dtype=bool)
    if hs_mode and hs_keys and holiday_calendar is not None:
        hs_mask = np.array(
            [holiday_calendar.window_key(d) in hs_keys for d in dates], dtype=bool
        )
    if not hs_mask.any():
        hs_mode = None
    hs_report: dict = {"mode": hs_mode, "n_dates": int(hs_mask.sum()), "properties": {}}
    for prop, g in adr_property.groupby("property"):
        model_name = (
            str(model_by_property.get(str(prop), "seasonal_naive"))
            if isinstance(model_by_property, dict)
            else str(model_by_property)
        )
        p = pick.loc[pick["property"] == prop]
        if rate_mix is not None:
            rp = rate_mix.loc[rate_mix["property"] == prop]
            if not rp.empty:
                daily = rp.groupby(["property", "stay_date", "ratecode"], as_index=False)[
                    ["rooms_sold", "room_revenue"]
                ].sum()
                daily = daily.loc[
                    (daily["stay_date"] <= pd.Timestamp(cutoff))
                    & (daily["rooms_sold"] > 0)
                ].copy()
                daily["adr_rate"] = daily["room_revenue"] / daily["rooms_sold"]
                start = pd.Timestamp(cutoff) - pd.Timedelta(days=mix_window_days)
                recent = daily.loc[daily["stay_date"] > start]
                if recent.empty:
                    recent = daily
                weights = (
                    recent.groupby("ratecode")["rooms_sold"].sum()
                )
                total_w = float(weights.sum())
                if total_w > 0 and len(weights) >= 1:
                    rate_preds: list[pd.Series] = []
                    keep: list[str] = []
                    w_vals: list[float] = []
                    for rate, cnt in weights.items():
                        rseries = daily.loc[
                            (daily["ratecode"] == rate)
                            & (daily["stay_date"] <= pd.Timestamp(cutoff)),
                            ["property", "stay_date", "adr_rate"],
                        ].rename(columns={"adr_rate": "room_nights"})
                        if len(rseries) < int(min_obs):
                            continue
                        fitted = fit_candidate(
                            model_name, rseries, p, cutoff, horizon,
                            curve_params, holiday_calendar,
                        )
                        pred = predict_candidate(fitted, p, dates)
                        rate_preds.append(
                            pd.Series(
                                np.maximum(pred["raw_forecast_rn"].to_numpy(dtype=float), 0.0),
                                index=dates,
                            )
                        )
                        keep.append(str(rate))
                        w_vals.append(float(cnt))
                    if rate_preds:
                        w = np.asarray(w_vals, dtype=float)
                        w = w / w.sum()
                        blended = sum(ww * s for ww, s in zip(w, rate_preds))
                        if hs_mode == "property":
                            fitted_p = fit_candidate(
                                model_name, g, p, cutoff, horizon,
                                curve_params, holiday_calendar,
                            )
                            prop_pred = np.maximum(
                                predict_candidate(fitted_p, p, dates)[
                                    "raw_forecast_rn"
                                ].to_numpy(dtype=float),
                                0.0,
                            )
                            blended = blended.where(~hs_mask, prop_pred)
                            hs_report["properties"][str(prop)] = "property_series"
                        elif hs_mode == "ly_mix":
                            from src.forecasting.adr_candidates import ly_date

                            ly_days = {
                                ly_date(d, holiday_calendar) for d in dates[hs_mask]
                            }
                            ly_sold = (
                                daily.loc[daily["stay_date"].isin(ly_days)]
                                .groupby("ratecode")["rooms_sold"].sum()
                            )
                            w_ly = np.asarray(
                                [float(ly_sold.get(r, 0.0)) for r in keep], dtype=float
                            )
                            if w_ly.sum() > 0:
                                w_ly = w_ly / w_ly.sum()
                                hs_blend = sum(ww * s for ww, s in zip(w_ly, rate_preds))
                                blended = blended.where(~hs_mask, hs_blend)
                                hs_report["properties"][str(prop)] = "ly_mix"
                            else:
                                hs_report["properties"][str(prop)] = "sin_mezcla_ly"
                        parts.append(
                            pd.DataFrame(
                                {
                                    "property": prop, "stay_date": dates,
                                    "adr_forecast": blended.to_numpy(),
                                    "adr_model_name": f"{model_name}+rate_mix",
                                }
                            )
                        )
                        used.append(str(prop))
                        continue
        fitted = fit_candidate(
            model_name, g, p, cutoff, horizon, curve_params, holiday_calendar
        )
        pred = predict_candidate(fitted, p, dates)
        parts.append(
            pd.DataFrame(
                {
                    "property": prop, "stay_date": dates,
                    "adr_forecast": np.maximum(
                        pred["raw_forecast_rn"].to_numpy(dtype=float), 0.0
                    ),
                    "adr_model_name": model_name,
                }
            )
        )
    out = pd.concat(parts, ignore_index=True)
    return out, {
        "source": "rate_mix" if used else "property_adr_series",
        "properties_with_rate_mix": used,
        "n_rate_series": int(len(used)),
        "high_season": hs_report,
    }