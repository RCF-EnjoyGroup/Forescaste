"""Celda de calibración agrupada del rabillo largo — pool_long_tail.

Contexto (corrida de verificación real-20261111-0842): con 4 folds × 90d de
horizonte, la banda ``90+`` produce 4 observaciones por propiedad (1 día de
horizonte × 4 folds) — siempre por debajo de ``min_obs`` (20). El resultado
es estructural: las 6 celdas ``90+`` del manifiesto quedan bloqueadas con
razón ``n<20 o sin reales`` y el sesgo documentado a ese lead (+16.9% en el
backtest) NUNCA se corrige, mientras la banda ``60-89`` — mismo rabillo,
misma física de reserva— tiene ~120 observaciones y sí corrige.

El knob une ``60-89`` y ``90+`` en UNA celda de estimación
``(propiedad, "60+")`` con n≈124: el estimador existente (gates de
consistencia, shrinkage, clip) opera sobre la celda agrupada y el factor se
publica EXPANDIDO a las bandas canónicas, de modo que el reporte, el
manifiesto y los consumidores de factores no cambian de forma.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.evaluation.breakdowns import calibration_band
from src.forecasting.core import apply_bias_factors, lead_bias_factors

DEM_VACIA = pd.DataFrame(columns=["property", "stay_date", "room_nights"])
MBP = {"TEST": "m"}
BLEND = {"TEST": {}}


# ---------- fixtures sintéticas ----------


def _fold_predictions_rabillo(
    n_folds: int = 4,
    n_dias: int = 90,
    over: float = 0.30,
    fold_over: list[float] | None = None,
) -> pd.DataFrame:
    """Folds con sobre-pronóstico SOLO en el rabillo largo (lead >= 60).

    Un fold = 90 días de horizonte (leads 1..90), así que la banda
    ``60-89`` acumula 30 obs por fold y ``90+`` exactamente 1: la muestra
    del lead 90 es 4 obs con 4 folds, imposible para cualquier gate.
    """
    rows = []
    for fold in range(n_folds):
        bias_tail = over if fold_over is None else float(fold_over[fold])
        base = pd.Timestamp("2026-01-01") + pd.Timedelta(days=90 * fold)
        for off in range(1, n_dias + 1):
            lead = off
            d = base + pd.Timedelta(days=off)
            actual = 100.0
            bias = bias_tail if lead >= 60 else 0.0
            rows.append({"property": "TEST", "fold": fold, "model": "m",
                         "stay_date": d, "lead_days": lead,
                         "forecast": actual * (1.0 + bias), "actual": actual})
    return pd.DataFrame(rows)


# ---------- 1. helper de banda de calibración ----------


def test_calibration_band_une_el_rabillo_largo():
    """Leads >= 60 comparten celda; el resto mantiene la banda canónica."""
    assert calibration_band(1) == "1-2"
    assert calibration_band(45) == "30-59"
    assert calibration_band(60) == "60+"
    assert calibration_band(89) == "60+"
    assert calibration_band(90) == "60+"
    assert calibration_band(365) == "60+"  # catch-all del rabillo


# ---------- 2. el problema que resuelve: 90+ sin corrección posible ----------


def test_sin_pool_la_banda_90_mas_queda_sin_corregir():
    """REGISTRO del defecto: n=4 en 90+ bloquea la corrección por min_obs."""
    preds = _fold_predictions_rabillo()
    factors, report = lead_bias_factors(preds, MBP, BLEND, DEM_VACIA)
    assert ("TEST", "60-89") in factors and factors[("TEST", "60-89")] < 1.0
    assert ("TEST", "90+") not in factors, (
        "90+ tiene 4 obs (< min_obs): hoy no se corrige nunca"
    )
    cell = next(c for c in report["cells"] if c["lead_band"] == "90+")
    assert cell["applied"] is False
    assert "n<" in cell["reason"]


# ---------- 3. pool activo: el rabillo comparte evidencia ----------


def test_pool_corrige_90_mas_con_la_evidencia_de_60_89():
    preds = _fold_predictions_rabillo()
    factors, report = lead_bias_factors(
        preds, MBP, BLEND, DEM_VACIA, pool_long_tail=True
    )
    f60 = factors[("TEST", "60-89")]
    f90 = factors[("TEST", "90+")]
    assert f90 == pytest.approx(f60), "mismo factor: celda agrupada única"
    assert f90 < 1.0, "sobre-pronóstico del rabillo → corrección a la baja"
    # la corrección agrupada NO es la de banda aislada: el shrinkage y el
    # bias se estiman con n≈124 en lugar de n=120
    assert report["n_corrected"] >= 2


def test_pool_desactivado_es_bit_a_bit_el_comportamiento_actual():
    preds = _fold_predictions_rabillo()
    f_def, r_def = lead_bias_factors(preds, MBP, BLEND, DEM_VACIA)
    f_off, r_off = lead_bias_factors(
        preds, MBP, BLEND, DEM_VACIA, pool_long_tail=False
    )
    assert f_def == f_off
    assert r_def == r_off


def test_pool_respeta_los_gates_de_la_celda_agrupada():
    """Sesgo que gira entre folds (consistencia 50%) → el rabillo NO corrige."""
    preds = _fold_predictions_rabillo(fold_over=[0.30, -0.30, 0.30, -0.30])
    factors, report = lead_bias_factors(
        preds, MBP, BLEND, DEM_VACIA, pool_long_tail=True
    )
    assert ("TEST", "60-89") not in factors
    assert ("TEST", "90+") not in factors
    for band in ("60-89", "90+"):
        cell = next(c for c in report["cells"] if c["lead_band"] == band)
        assert cell["cal_applied"] is False, "la celda agrupada se bloquea"
        assert "inestable" in str(cell["cal_reason"])
        assert cell["applied"] is False


def _fold_predictions_signos_opuestos() -> pd.DataFrame:
    """El caso FIESTA real: 60-89 sub-estima estable y 90+ sobre-estima.

    Con biases por fold elegidos para que la celda AGRUPADA tenga
    consistencia 50% (los folds marginales de 60-89 los voltea el sesgo
    grande de signo opuesto del único día de lead 90) mientras la celda
    propia de 60-89 es 100% consistente. Mismo patrón medido en
    real-20261112-0950: FIESTA 60-89 pasaba gates aislada (consistencia
    0.75) y la agrupación la bloqueaba (0.5).
    """
    bias_60 = [-0.10, -0.005, -0.09, -0.004]   # 4/4 negativo → estable
    bias_90 = [0.05, 0.60, 0.05, 0.60]         # voltea los folds 1 y 3
    rows = []
    for fold in range(4):
        base = pd.Timestamp("2026-01-01") + pd.Timedelta(days=90 * fold)
        for off in range(1, 91):
            lead = off
            d = base + pd.Timedelta(days=off)
            actual = 100.0
            if lead >= 90:
                bias = bias_90[fold]
            elif lead >= 60:
                bias = bias_60[fold]
            else:
                bias = 0.0
            rows.append({"property": "TEST", "fold": fold, "model": "m",
                         "stay_date": d, "lead_days": lead,
                         "forecast": actual * (1.0 + bias), "actual": actual})
    return pd.DataFrame(rows)


def test_celda_agrupada_bloqueada_no_borra_la_correccion_de_la_banda():
    """Regresión del A/B del 2026-11-12: agrupar no puede RESTAR correcciones.

    La celda agrupada se bloquea (signos opuestos entre 60-89 y 90+), pero
    la banda 60-89 aislada SÍ pasaba gates: su corrección sobrevive y solo
    90+ queda sin corregir, exactamente como sin el knob.
    """
    preds = _fold_predictions_signos_opuestos()

    f_off, r_off = lead_bias_factors(preds, MBP, BLEND, DEM_VACIA)
    assert f_off[("TEST", "60-89")] > 1.0, "control: la banda corrige al alza"
    assert ("TEST", "90+") not in f_off

    f_on, report = lead_bias_factors(
        preds, MBP, BLEND, DEM_VACIA, pool_long_tail=True
    )
    # la corrección de 60-89 SOBREVIVE a la agregación
    assert f_on[("TEST", "60-89")] == pytest.approx(f_off[("TEST", "60-89")])
    # 90+ sigue sin corrección: su celda agrupada se bloqueó (signos opuestos)
    assert ("TEST", "90+") not in f_on
    for band in ("60-89", "90+"):
        cell = next(c for c in report["cells"] if c["lead_band"] == band)
        assert cell["cal_applied"] is False
        assert cell["source"] == ("band" if band == "60-89" else "none")


def test_pool_no_toca_las_bandas_cortas():
    """El pooling es solo del rabillo: leads <= 59 conservan su celda."""
    preds = _fold_predictions_rabillo()
    f_off, _ = lead_bias_factors(preds, MBP, BLEND, DEM_VACIA)
    f_on, _ = lead_bias_factors(
        preds, MBP, BLEND, DEM_VACIA, pool_long_tail=True
    )
    for key, factor in f_off.items():
        if key[1] in ("60-89", "90+"):
            continue
        assert f_on[key] == pytest.approx(factor)


# ---------- 4. transparencia del manifiesto ----------


def test_reporte_declara_la_celda_agrupada_y_su_evidencia():
    preds = _fold_predictions_rabillo()
    _, report = lead_bias_factors(
        preds, MBP, BLEND, DEM_VACIA, pool_long_tail=True
    )
    for band in ("60-89", "90+"):
        cell = next(c for c in report["cells"] if c["lead_band"] == band)
        assert cell["cal_band"] == "60+"
        assert cell["cal_n_obs"] == pytest.approx(124)  # 120 + 4
        # el sesgo propio de la banda sigue publicado (auditoría)
        assert cell["rel_bias_banda"] == pytest.approx(0.30)
        assert cell["source"] == "pool"
        assert cell["applied"] is True
        assert cell["factor"] < 1.0
        assert cell["cal_applied"] is True


def test_reporte_sin_pool_mantiene_el_esquema_de_siempre():
    preds = _fold_predictions_rabillo()
    _, report = lead_bias_factors(preds, MBP, BLEND, DEM_VACIA)
    for cell in report["cells"]:
        assert cell["cal_band"] == cell["lead_band"], (
            "sin pooling la celda de calibración es la banda canónica"
        )
        assert cell["cal_n_obs"] == cell["n_obs"]


# ---------- 5. aplicación al forecast publicado ----------


def test_apply_expande_el_factor_agrupado_a_ambas_bandas():
    preds = _fold_predictions_rabillo()
    factors, _ = lead_bias_factors(
        preds, MBP, BLEND, DEM_VACIA, pool_long_tail=True
    )
    frame = pd.DataFrame({
        "property": ["TEST"] * 4,
        "stay_date": pd.date_range("2026-11-01", periods=4),
        "lead_days": [5, 45, 85, 90],
        "raw_forecast_rn": [100.0] * 4,
    })
    out = apply_bias_factors(frame, factors)
    factor_largo = factors[("TEST", "60-89")]
    assert out.loc[0, "bias_correction_factor"] == 1.0  # lead 5: sin sesgo
    assert out.loc[1, "bias_correction_factor"] == 1.0  # lead 45: sin sesgo
    assert out.loc[2, "bias_correction_factor"] == pytest.approx(factor_largo)
    assert out.loc[3, "bias_correction_factor"] == pytest.approx(factor_largo)
    assert np.allclose(
        out["raw_forecast_rn"].to_numpy(dtype=float),
        [100.0, 100.0, 100.0 * factor_largo, 100.0 * factor_largo],
    )


# ---------- 6. knob de configuración ----------


def test_knob_pool_long_tail_bajo_bias_correction():
    import yaml as _yaml
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    raw = _yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
    bc = (raw.get("monitoring") or {}).get("bias_correction") or {}
    assert isinstance(bc.get("pool_long_tail"), bool), (
        "pool_long_tail debe ser booleano dentro de monitoring.bias_correction"
    )
    mon = raw.get("monitoring") or {}
    assert "pool_long_tail" not in {
        k: v for k, v in mon.items() if k != "bias_correction"
    }, "no debe existir pool_long_tail fuera de bias_correccion"
