"""Sección de banda de exactitud por horizonte — palanca de gobernanza.

El forecast a más de 60 días se consume como BANDA de planeación, no como
compromiso diario. Esta prueba fija que la documentación técnica publica
los umbrales de la industria por horizonte y la regla de consumo, para
que el criterio de "confiable" no sea una negociación caso por caso.
"""

from __future__ import annotations

import pandas as pd
import pytest

from src.forecasting.runner import _technical_doc


class _DQ:
    status = "pass"
    error_count = 0
    warning_count = 2


def _doc(**kwargs):
    base = dict(
        sample_data=False,
        dq=_DQ(),
        metrics={"mape": 26.0, "wmape": 0.109, "bias": -0.002, "n_obs": 539},
        metrics_source="horizon_actuals",
        champion="pickup_curve",
        excluded_props_map={},
        cold_start_properties={},
    )
    base.update(kwargs)
    return _technical_doc(**base)


def test_doc_publica_banda_de_exactitud_por_horizonte():
    doc = _doc(
        benchmark_bands={
            "short": [0.07, 0.12], "mid": [0.18, 0.22], "long": [0.25, 0.30],
        }
    )
    assert "Banda de exactitud por horizonte" in doc
    # los umbrales de la industria viajan literales
    assert "7%" in doc and "18%" in doc and "25%" in doc
    assert "HospitalityOS" in doc
    # las tres bandas con su horizonte
    assert "corto (leads 1-7d)" in doc
    assert "medio (8-30d)" in doc
    assert "largo (31-90d)" in doc


def test_doc_declara_la_regla_de_consumo_a_mas_de_60_dias():
    """La regla operativa: a >60d se consume banda + granularidad semanal."""
    doc = _doc(
        benchmark_bands={
            "short": [0.07, 0.12], "mid": [0.18, 0.22], "long": [0.25, 0.30],
        }
    )
    assert "> 60 días" in doc or "> 60 d" in doc
    assert "P10-P90" in doc
    assert "SEMANAL" in doc.upper()
    # el punto a leads largos se declara direccional, no compromiso
    assert "dirección" in doc


def test_doc_sin_bandas_configuradas_no_rompe():
    doc = _doc(benchmark_bands=None)
    assert "Documentación técnica" in doc
    assert "Banda de exactitud por horizonte" not in doc
