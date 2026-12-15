"""Candidatos de ADR con calendario (model-adr-revenue, sección 7)."""

import numpy as np
import pandas as pd
import pytest

from src.features.holidays import build_holiday_calendar
from src.forecasting.adr_candidates import ly_date
from src.forecasting.core import (
    ADR_CANDIDATE_MODELS,
    CANDIDATE_MODELS,
    fit_candidate,
    predict_candidate,
)

CAL = build_holiday_calendar(range(2023, 2028), ("CR", "US"), 4)


def _adr_series(start="2024-01-01", end="2026-11-30", peak=2.0, prop="LIREL"):
    """ADR diario con pico de fin de año (×peak del 20-dic al 2-ene)."""
    dates = pd.date_range(start, end, freq="D")
    base = 300 + 30 * (dates.day_of_week >= 4)
    md = dates.month * 100 + dates.day
    mult = np.where((md >= 1220) | (md <= 102), peak, 1.0)
    return pd.DataFrame(
        {"property": prop, "stay_date": dates, "room_nights": base * mult}
    )


def _pick(dem):
    rows = []
    for d in dem["stay_date"][::5]:
        for lead in (1, 7, 14, 30, 60, 90):
            rows.append({
                "property": dem["property"].iloc[0], "stay_date": d,
                "snapshot_date": d - pd.Timedelta(days=lead), "lead_days": lead,
                "pickup_rn": 50.0 - lead / 3,
            })
    return pd.DataFrame(rows)


def test_candidatos_adr_fuera_del_benchmark_de_rn():
    assert not set(ADR_CANDIDATE_MODELS) & set(CANDIDATE_MODELS)


def test_ly_date_fuera_de_feriado_es_mismo_dia_de_semana():
    d = pd.Timestamp("2026-06-10")  # sin feriado cerca
    ly = ly_date(d, CAL)
    assert ly == d - pd.Timedelta(days=364)
    assert ly.day_of_week == d.day_of_week


def test_ly_date_alinea_semana_santa_movible():
    # Viernes Santo 2026 = 3-abr; 2025 = 18-abr (más de 2 semanas de diferencia)
    d = pd.Timestamp("2026-04-03")
    ly = ly_date(d, CAL)
    assert abs((ly - pd.Timestamp("2025-04-18")).days) <= 1
    assert abs((d - pd.Timedelta(days=364) - pd.Timestamp("2025-04-18")).days) > 7


def test_ly_trend_capta_el_pico_de_fin_de_ano():
    dem = _adr_series()
    c = pd.Timestamp("2026-11-30")
    dates = pd.date_range("2026-12-01", "2026-12-31", freq="D")
    pick = _pick(dem)
    fit = fit_candidate("adr_ly_trend", dem, pick, c, 31, None, CAL)
    pred = predict_candidate(fit, pick, dates).set_index("stay_date")["raw_forecast_rn"]
    peak = pred.loc["2026-12-24":"2026-12-31"].mean()
    normal = pred.loc["2026-12-02":"2026-12-12"].mean()
    assert peak / normal > 1.7

    naive = fit_candidate("seasonal_naive", dem, pick, c, 31, None, CAL)
    pn = predict_candidate(naive, pick, dates).set_index("stay_date")["raw_forecast_rn"]
    assert pn.loc["2026-12-24":"2026-12-31"].mean() / normal < 1.2


@pytest.mark.parametrize("model", ADR_CANDIDATE_MODELS)
def test_sin_lookahead(model):
    dem = _adr_series(end="2026-12-31")
    pick = _pick(dem)
    c = pd.Timestamp("2026-10-31")
    dates = pd.date_range("2026-11-01", periods=30, freq="D")
    a = predict_candidate(fit_candidate(model, dem, pick, c, 30, None, CAL), pick, dates)
    dem2 = dem.copy()
    dem2.loc[dem2["stay_date"] > c, "room_nights"] *= 5  # el futuro cambia
    b = predict_candidate(fit_candidate(model, dem2, pick, c, 30, None, CAL), pick, dates)
    assert np.allclose(a["raw_forecast_rn"], b["raw_forecast_rn"])


@pytest.mark.parametrize("model", ADR_CANDIDATE_MODELS)
def test_sin_ano_previo_cae_al_nivel_reciente(model):
    dem = _adr_series(start="2026-06-01", end="2026-11-30", peak=1.0)
    c = pd.Timestamp("2026-11-30")
    dates = pd.date_range("2026-12-01", periods=10, freq="D")
    pick = _pick(dem)
    pred = predict_candidate(
        fit_candidate(model, dem, pick, c, 10, None, CAL), pick, dates
    )["raw_forecast_rn"]
    assert np.isfinite(pred).all()
    assert 250 < pred.mean() < 400


def test_adr_gbm_entrena_con_pickup_y_capta_el_pico():
    dem = _adr_series()
    pick = _pick(dem)
    c = pd.Timestamp("2026-11-30")
    fit = fit_candidate("adr_gbm", dem, pick, c, 31, None, CAL)
    assert fit.artifact is not None
    assert "current_booked_rn" in fit.artifact.features
    dates = pd.date_range("2026-12-01", "2026-12-31", freq="D")
    pred = predict_candidate(fit, pick, dates).set_index("stay_date")["raw_forecast_rn"]
    assert pred.loc["2026-12-24":"2026-12-31"].mean() / pred.loc["2026-12-02":"2026-12-12"].mean() > 1.5


def test_real_fold_metrics_por_defecto_evalua_solo_los_7_de_rn():
    import inspect

    from src.forecasting.run_real import real_fold_metrics

    assert inspect.signature(real_fold_metrics).parameters["models"].default is None
