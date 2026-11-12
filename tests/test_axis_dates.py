"""Eje de fechas de los gráficos — sin etiquetas de mes repetidas.

El reporte mostraba "Nov Nov Nov Dic Dic Dic" en el eje X: cada tick del
locator automático llevaba el mes completo (`DateFormatter("%b")`) aunque
el mes no hubiera cambiado respecto al tick anterior. El eje nuevo muestra
el mes en español y el año SOLO cuando cambia.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from src.reporting.visual_report import _eje_fechas  # noqa: E402


def _axis(fechas: pd.DatetimeIndex, valores=None):
    fig, ax = plt.subplots()
    ax.plot(fechas, range(len(fechas)) if valores is None else valores)
    return fig, ax


def _etiquetas(fig, ax) -> list[str]:
    fig.canvas.draw()  # fuerza el cálculo de ticks
    return [t.get_text() for t in ax.get_xticklabels() if t.get_text()]


def test_eje_sin_meses_repetidos_en_horizonte_de_90_dias():
    fechas = pd.date_range("2026-11-01", periods=90, freq="D")
    fig, ax = _axis(fechas)
    _eje_fechas(ax)
    etiquetas = _etiquetas(fig, ax)
    assert len(etiquetas) >= 2, f"se esperaban varias marcas: {etiquetas}"
    assert len(set(etiquetas)) == len(etiquetas), (
        f"etiquetas repetidas en el eje: {etiquetas}"
    )


def test_eje_recorre_los_meses_del_horizonte():
    fechas = pd.date_range("2026-11-01", periods=90, freq="D")
    fig, ax = _axis(fechas)
    _eje_fechas(ax)
    etiquetas = _etiquetas(fig, ax)
    unidas = " ".join(etiquetas)
    assert "nov" in unidas and "dic" in unidas and "ene" in unidas, (
        f"el eje debe recorrer nov→dic→ene: {etiquetas}"
    )


def test_eje_muestra_el_año_solo_cuando_cambia():
    fechas = pd.date_range("2026-11-15", periods=100, freq="D")  # cruza a 2027
    fig, ax = _axis(fechas)
    _eje_fechas(ax)
    etiquetas = _etiquetas(fig, ax)
    con_anio = [e for e in etiquetas if "26" in e or "27" in e]
    assert con_anio, f"alguna etiqueta debe llevar el año: {etiquetas}"
    # el año aparece en el primer tick y en el que cruza de año, no en todos
    assert len(con_anio) <= 2, f"el año no debe repetirse: {etiquetas}"


def test_eje_en_español_no_dec():
    fechas = pd.date_range("2026-11-01", periods=60, freq="D")
    fig, ax = _axis(fechas)
    _eje_fechas(ax)
    etiquetas = " ".join(_etiquetas(fig, ax))
    assert "dec" not in etiquetas.lower().replace("dic", ""), (
        "los meses deben salir en español (dic, no dec)"
    )


def test_eje_acepta_limite_de_marcas():
    """Small multiples: menos marcas para que quepan en paneles chicos."""
    fechas = pd.date_range("2026-11-01", periods=90, freq="D")
    fig, ax = _axis(fechas)
    _eje_fechas(ax, maxticks=3)
    etiquetas = _etiquetas(fig, ax)
    assert 2 <= len(etiquetas) <= 3, f"maxticks=3 debe limitar las marcas: {etiquetas}"


def test_eje_no_rompe_con_rango_largo_de_varios_años():
    fechas = pd.date_range("2024-01-01", periods=1000, freq="D")
    fig, ax = _axis(fechas)
    _eje_fechas(ax)
    etiquetas = _etiquetas(fig, ax)
    assert len(set(etiquetas)) == len(etiquetas), (
        f"tampoco se repiten con rango multi-anual: {etiquetas}"
    )
