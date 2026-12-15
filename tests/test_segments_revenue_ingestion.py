"""Tests de la dimensión segmento y Room Revenue en ingesta
(cambio add-segment-revenue-forecast, tasks 1.2-1.4)."""

import pandas as pd
import pytest

from src.config import load_config
from src.data.pipeline import normalize_sources
from src.data.schema import SchemaDetectionError, SourceKind, detect_schema
from src.validation.quality import (
    check_duplicates,
    check_rn_over_capacity,
    check_segment_reconciliation,
)

HINTS = {
    "property": ["property", "hotel_id", "propiedad"],
    "date": ["date", "stay_date", "fecha"],
    "capacity": ["capacity", "inventory"],
    "demand": ["room_nights", "rooms_sold", "rn"],
    "pickup": ["pickup_rn", "current_rn"],
    "snapshot": ["snapshot_date", "as_of"],
    "lead": ["lead_days", "lead"],
    "segment": ["market_segment", "segment"],
    "revenue": ["room_revenue", "revenue"],
}


def _demand(**extra) -> pd.DataFrame:
    base = {
        "property": ["FIESTA", "FIESTA"],
        "stay_date": ["2026-01-01", "2026-01-02"],
        "rooms_sold": [10, 12],
    }
    base.update(extra)
    return pd.DataFrame(base)


def test_detecta_segmento_y_revenue():
    df = _demand(room_revenue=[1000.0, 1200.0], market_segment=["Transient", "Group"])
    s = detect_schema(df, SourceKind.DEMAND, HINTS)
    assert s.roles["demand"] == "rooms_sold"
    assert s.roles["revenue"] == "room_revenue"
    assert s.roles["segment"] == "market_segment"


def test_revenue_nunca_es_la_metrica_de_demanda():
    df = pd.DataFrame(
        {"property": ["A"], "stay_date": ["2026-01-01"], "room_revenue": [100.0]}
    )
    with pytest.raises(SchemaDetectionError):
        detect_schema(df, SourceKind.DEMAND, HINTS)


def test_segmento_nunca_es_la_propiedad():
    df = pd.DataFrame(
        {"market_segment": ["Transient"], "stay_date": ["2026-01-01"], "rooms_sold": [1]}
    )
    with pytest.raises(SchemaDetectionError):
        detect_schema(df, SourceKind.DEMAND, HINTS)


def test_coerce_conserva_segmento_texto_y_na():
    df = pd.DataFrame(
        {
            "property": ["A", "A"],
            "stay_date": ["2026-01-01", "2026-01-02"],
            "rooms_sold": [1, 2],
            "market_segment": [" Transient ", None],
            "room_revenue": ["100.5", "200"],
        }
    )
    s = detect_schema(df, SourceKind.DEMAND, HINTS)
    out = s.coerce(df)
    assert out["market_segment"].iloc[0] == "Transient"
    assert pd.isna(out["market_segment"].iloc[1])
    assert pd.api.types.is_numeric_dtype(out["room_revenue"])


def test_duplicado_se_evalua_por_segmento():
    df = pd.DataFrame(
        {
            "property": ["A"] * 3,
            "date": ["2026-01-01"] * 3,
            "room_nights": [1, 2, 3],
            "market_segment": ["Transient", "Group", "Transient"],
        }
    )
    s = detect_schema(df, SourceKind.DEMAND, HINTS)
    issues = check_duplicates(df, s)
    assert len(issues) == 1
    assert issues[0].check == "duplicate_property_date"
    assert issues[0].records == 2  # el par duplicado de Transient, no las 3 filas


def test_rn_sobre_capacidad_agrega_segmentos():
    demand = pd.DataFrame(
        {
            "property": ["A", "A"],
            "date": ["2026-01-01", "2026-01-01"],
            "room_nights": [60, 60],
            "market_segment": ["Transient", "Group"],
        }
    )
    capacity = pd.DataFrame({"property": ["A"], "date": ["2026-01-01"], "capacity": [100]})
    d_s = detect_schema(demand, SourceKind.DEMAND, HINTS)
    c_s = detect_schema(capacity, SourceKind.CAPACITY, HINTS)
    issues = check_rn_over_capacity(demand, d_s, capacity, c_s)
    assert len(issues) == 1
    assert issues[0].check == "rn_over_capacity"
    assert issues[0].records == 1  # una fecha, no dos filas de segmento


def test_cuadre_segmento_contra_total():
    df = pd.DataFrame(
        {
            "property": ["A", "A", "A"],
            "date": ["2026-01-01"] * 3,
            "room_nights": [100, 60, 30],
            "market_segment": ["ALL", "Transient", "Group"],
        }
    )
    s = detect_schema(df, SourceKind.DEMAND, HINTS)
    issues = check_segment_reconciliation(df, s)
    assert len(issues) == 1
    assert issues[0].check == "segment_total_mismatch"
    assert issues[0].severity == "error"


def test_cuadre_segmento_correcto_no_reporta():
    df = pd.DataFrame(
        {
            "property": ["A", "A", "A"],
            "date": ["2026-01-01"] * 3,
            "room_nights": [100, 60, 40],
            "market_segment": ["ALL", "Transient", "Group"],
        }
    )
    s = detect_schema(df, SourceKind.DEMAND, HINTS)
    assert check_segment_reconciliation(df, s) == []


def test_segmento_nulo_es_error():
    df = pd.DataFrame(
        {"property": ["A"], "date": ["2026-01-01"], "room_nights": [5], "market_segment": [None]}
    )
    s = detect_schema(df, SourceKind.DEMAND, HINTS)
    issues = check_segment_reconciliation(df, s)
    assert len(issues) == 1
    assert issues[0].check == "segment_missing"


def test_normaliza_segmento_implicito_all():
    df = pd.DataFrame(
        {"property": ["A"], "stay_date": ["2026-01-01"], "rooms_sold": [5]}
    )
    s = detect_schema(df, SourceKind.DEMAND, HINTS)
    out = normalize_sources({"demand": (s.coerce(df), s)})
    df_out, schema_out = out["demand"]
    assert list(df_out["market_segment"]) == ["ALL"]
    assert schema_out.roles["segment"] == "market_segment"