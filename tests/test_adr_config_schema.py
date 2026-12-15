"""Configuración y esquema del modelo de ADR (tasks 1.1-1.2)."""

import pandas as pd

from src.config import load_config
from src.data.schema import SourceKind, detect_schema

HINTS = {
    "property": ["property"],
    "date": ["stay_date"],
    "demand": ["rooms_sold"],
    "revenue": ["room_revenue"],
    "segment": ["market_segment"],
    "rate": ["ratecode", "room_type"],
}


def test_config_adr_defaults():
    cfg = load_config(env={})
    # encendido por defecto desde 2026-12-15 (run_real calcula RN, RR y ADR)
    assert cfg.adr["enabled"] is True
    assert cfg.adr["publish"] is True
    assert cfg.adr["publish_override"] == ""
    assert cfg.adr["adr_wmape"] == 0.25
    assert cfg.adr["revenue_wmape"] == 0.20
    assert cfg.adr["min_obs"] == 30
    assert cfg.adr["candidates"] == [
        "seasonal_naive", "ets", "sarimax", "adr_ly_trend", "adr_gbm",
    ]
    assert "ratecode" in cfg.column_hints["rate"]


def test_schema_detecta_ratecode_como_categoria():
    df = pd.DataFrame(
        {
            "property": ["A"] * 3,
            "stay_date": pd.date_range("2026-01-01", periods=3),
            "market_segment": ["Transient"] * 3,
            "ratecode": ["BAR", "BAR", "CORP"],
            "rooms_sold": [10, 12, 8],
            "room_revenue": [1200.0, 1440.0, 800.0],
        }
    )
    s = detect_schema(df, SourceKind.DEMAND, HINTS)
    assert s.roles["rate"] == "ratecode"
    out = s.coerce(df)
    assert out["ratecode"].tolist() == ["BAR", "BAR", "CORP"]


def test_schema_sin_fuente_de_tarifa_no_falla():
    df = pd.DataFrame(
        {
            "property": ["A"],
            "stay_date": ["2026-01-01"],
            "rooms_sold": [10],
            "room_revenue": [1000.0],
        }
    )
    s = detect_schema(df, SourceKind.DEMAND, HINTS)
    assert "rate" not in s.roles