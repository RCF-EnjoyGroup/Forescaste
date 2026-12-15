"""Tests de la capa de segmentos: reconciliación, mix y elegibilidad (tasks 3.2-3.3)."""

import numpy as np
import pandas as pd
import pytest

from src.forecasting.segments import (
    OTHERS_SEGMENT,
    apply_unknown_policy,
    eligible_segments,
    latest_mix,
    mix_forecast,
    reconcile_segments,
    segment_catalog,
)


def _raw(values, booked=None, prop="A", date="2026-01-01"):
    return pd.DataFrame(
        {
            "property": [prop] * len(values),
            "stay_date": pd.to_datetime([date] * len(values)),
            "market_segment": [f"S{i}" for i in range(len(values))],
            "segment_forecast_rn": values,
            "current_booked_rn": booked if booked is not None else [0] * len(values),
        }
    )


def _totals(total, prop="A", date="2026-01-01"):
    return pd.DataFrame(
        {"property": [prop], "stay_date": pd.to_datetime([date]), "final_forecast_rn": [total]}
    )


def test_reconciliacion_suma_exacta_al_total():
    out, rep = reconcile_segments(_raw([60.0, 50.0]), _totals(100.0))
    assert out["segment_forecast_rn"].sum() == pytest.approx(100.0)
    assert out["segment_forecast_rn"].tolist() == pytest.approx([54.5454, 45.4545], rel=1e-3)
    assert rep["gap_pre_reconciliation"] == pytest.approx(-10.0)


def test_reconciliacion_clip_se_declara_y_total_manda():
    out, rep = reconcile_segments(
        _raw([10.0, 10.0]), _totals(300.0), clip=(0.5, 2.0)
    )
    assert out["segment_forecast_rn"].sum() == pytest.approx(300.0)
    assert rep["n_dates_clipped"] == 1
    assert rep["n_dates_forced_residual"] == 1


def test_piso_de_reservas_respetado_sin_invertir_orden():
    out, rep = reconcile_segments(
        _raw([70.0, 20.0], booked=[5.0, 40.0]), _totals(100.0)
    )
    vals = out["segment_forecast_rn"].tolist()
    assert vals[1] >= 40.0 - 1e-6  # piso del segmento con 40 en libros
    assert sum(vals) == pytest.approx(100.0)
    assert vals[0] > vals[1]  # el orden por demanda no se invierte
    assert rep["floor_shortfall_total"] == 0.0


def test_piso_mayor_al_total_declara_faltante():
    out, rep = reconcile_segments(
        _raw([10.0, 10.0], booked=[40.0, 30.0]), _totals(50.0)
    )
    assert out["segment_forecast_rn"].sum() == pytest.approx(50.0)
    assert rep["floor_shortfall_total"] == pytest.approx(20.0)


def test_segmento_sin_forecast_usa_mix():
    totals = _totals(100.0)
    mix = pd.DataFrame(
        {"property": ["A", "A"], "market_segment": ["S0", "S1"], "mix_share": [0.25, 0.75]}
    )
    out = mix_forecast(totals, mix)
    assert out["segment_forecast_rn"].tolist() == pytest.approx([25.0, 75.0])


def test_elegibilidad_por_volumen():
    df = pd.DataFrame(
        {
            "market_segment": ["Big"] * 50 + ["Tiny"] * 5,
            "room_nights": [10] * 50 + [1] * 5,
        }
    )
    assert eligible_segments(df, min_obs=30, min_rn=100) == ["Big"]


def test_politica_desconocidos_otros_o_excluir():
    df = pd.DataFrame({"market_segment": ["A", "Nuevo"], "room_nights": [1, 2]})
    others, info = apply_unknown_policy(df, known={"A"}, policy="others")
    assert others["market_segment"].tolist() == ["A", OTHERS_SEGMENT]
    assert info["unknown"] == ["Nuevo"]
    excluded, _ = apply_unknown_policy(df, known={"A"}, policy="exclude")
    assert excluded["market_segment"].tolist() == ["A"]


def test_mix_as_of_ignora_futuro():
    df = pd.DataFrame(
        {
            "property": ["A"] * 4,
            "stay_date": pd.to_datetime(
                ["2026-01-01", "2026-01-02", "2026-01-03", "2026-02-01"]
            ),
            "market_segment": ["S0", "S1", "S0", "S1"],
            "room_nights": [30, 10, 30, 1000],  # el futuro no debe pesar
        }
    )
    mix = latest_mix(df, cutoff=pd.Timestamp("2026-01-03"), window_days=28)
    shares = dict(zip(mix["market_segment"], mix["mix_share"]))
    assert shares["S0"] == pytest.approx(60 / 70)
    assert shares["S1"] == pytest.approx(10 / 70)


def test_catalogo_de_segmentos():
    df = pd.DataFrame({"market_segment": ["A", "A", "B"]})
    assert segment_catalog(df) == {"A": 2, "B": 1}