"""Tests del ajuste por ritmo de reservas (pace YoY) de la curva de pickup
(openspec 2026-12-15-pickup-pace-adjustment)."""

import numpy as np
import pandas as pd
import pytest

from src.forecasting.core import (
    PACE_DEFAULTS,
    fit_candidate,
    pace_factor,
    predict_candidate,
)

CUTOFF = pd.Timestamp("2026-09-14")


def _pick(scale_now: float = 1.0, start="2024-01-01", end="2026-12-31",
          extra_after_cutoff: float | None = None) -> pd.DataFrame:
    """Snapshots sintéticos: booked = 100·(1 − lead/120) por estancia; las
    estancias posteriores a (corte − 364d + 120d) se escalan por scale_now
    (este año se reserva a otro ritmo)."""
    rows = []
    stays = pd.date_range(start, end, freq="D")
    for stay in stays:
        k = scale_now if stay > CUTOFF - pd.Timedelta(days=200) else 1.0
        for lead in (1, 3, 7, 14, 21, 30, 45, 60, 75, 90, 105):
            snap = stay - pd.Timedelta(days=lead)
            val = 100.0 * (1 - lead / 120.0) * k
            if extra_after_cutoff is not None and snap > CUTOFF:
                val *= extra_after_cutoff
            rows.append((
                "P", stay, snap, lead, val,
            ))
    return pd.DataFrame(
        rows, columns=["property", "stay_date", "snapshot_date", "lead_days", "pickup_rn"]
    )


def _demand(end="2026-12-31") -> pd.DataFrame:
    stays = pd.date_range("2024-01-01", end, freq="D")
    return pd.DataFrame({"property": "P", "stay_date": stays, "room_nights": 100.0})


def test_pace_factor_ritmo_mas_lento():
    f, det = pace_factor(_pick(scale_now=0.8), "P", CUTOFF, {"enabled": True})
    assert det["ratio"] == pytest.approx(0.8, rel=1e-6)
    assert f == pytest.approx(0.9)  # 1 + 0.5·(0.8 − 1)


def test_pace_factor_clip():
    f, _ = pace_factor(_pick(scale_now=0.2), "P", CUTOFF, {"enabled": True})
    assert f == pytest.approx(0.75)


def test_pace_factor_sin_lookahead():
    """Snapshots posteriores al corte no cambian el factor."""
    base, _ = pace_factor(_pick(scale_now=0.8), "P", CUTOFF, {"enabled": True})
    con_futuro, _ = pace_factor(
        _pick(scale_now=0.8, extra_after_cutoff=5.0), "P", CUTOFF, {"enabled": True}
    )
    assert con_futuro == pytest.approx(base)


def test_pace_factor_sin_evidencia_es_neutro():
    f, det = pace_factor(_pick(start="2026-03-01"), "P", CUTOFF, {"enabled": True})
    assert f == 1.0
    assert det["reason"] == "sin evidencia suficiente"


def test_default_apagado():
    assert PACE_DEFAULTS["enabled"] is False
    pick, dem = _pick(scale_now=0.8), _demand()
    dates = pd.date_range(CUTOFF + pd.Timedelta(days=1), periods=90, freq="D")
    off = fit_candidate("pickup_curve", dem, pick, CUTOFF, 90,
                        curve_params={"pace_adjustment": {"enabled": False}})
    plain = fit_candidate("pickup_curve", dem, pick, CUTOFF, 90)
    assert off.pace_factor == 1.0
    a = predict_candidate(off, pick, dates)["raw_forecast_rn"].to_numpy()
    b = predict_candidate(plain, pick, dates)["raw_forecast_rn"].to_numpy()
    np.testing.assert_allclose(a, b)


def test_predict_escala_solo_pickup_restante_a_lead_largo():
    pick, dem = _pick(scale_now=0.8), _demand()
    dates = pd.date_range(CUTOFF + pd.Timedelta(days=1), periods=90, freq="D")
    off = fit_candidate("pickup_curve", dem, pick, CUTOFF, 90)
    on = fit_candidate("pickup_curve", dem, pick, CUTOFF, 90,
                       curve_params={"pace_adjustment": {"enabled": True}})
    assert on.pace_factor == pytest.approx(0.9)
    p_off = predict_candidate(off, pick, dates)
    p_on = predict_candidate(on, pick, dates)
    lead = np.asarray([(d - CUTOFF).days for d in dates])
    corto = lead < 30
    np.testing.assert_allclose(
        p_on.loc[corto, "raw_forecast_rn"], p_off.loc[corto, "raw_forecast_rn"]
    )
    largo = ~corto
    exp_off = p_off.loc[largo, "raw_forecast_rn"] - p_off.loc[largo, "current_booked_rn"]
    exp_on = p_on.loc[largo, "raw_forecast_rn"] - p_on.loc[largo, "current_booked_rn"]
    np.testing.assert_allclose(exp_on.to_numpy(), 0.9 * exp_off.to_numpy())
