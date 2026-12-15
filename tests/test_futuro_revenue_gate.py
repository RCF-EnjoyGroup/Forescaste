"""Puerta de RR/ADR en modo --futuro (corrida 2026-12-15 caía con
"sin observaciones válidas para calcular métricas").

En --futuro la evaluación inyectada (backtest T-h) solo pronostica RN: no hay
pares revenue real vs forecast. La puerta hereda la última corrida de
verificación (`real`) del registro; sin ella, falla con motivo explícito y la
corrida NO se cae.
"""

import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from src.forecasting.runner import _inherited_revenue_gate, run_end_to_end
from tests.test_segment_revenue_e2e import _capacity, _demand, _pickup, cfg  # noqa: F401

ADR_CFG = {
    "enabled": True, "publish": True, "adr_wmape": 0.25,
    "revenue_wmape": 0.15, "min_obs": 30, "publish_override": "",
}


def _registry(rev_wmape: float, adr_wmape: float = 0.18, n: int = 539) -> dict:
    return {
        "registry_version": 1,
        "records": [
            {"run_id": "futuro-x", "mode": "futuro", "adr_metrics": {}},
            {
                "run_id": "real-ok", "mode": "real", "cutoff": "2026-09-15",
                "adr_metrics": {
                    "global": {"wmape": rev_wmape, "n_obs": n},
                    "adr": {"wmape": adr_wmape, "n_obs": n},
                    "by_property": [], "by_segment": [],
                },
            },
        ],
    }


def test_sin_registro_la_puerta_falla_con_motivo():
    metrics, gate = _inherited_revenue_gate(None, ADR_CFG, "injected_backtest")
    assert gate["passed"] is False
    assert "sin revenue evaluable" in gate["reasons"][0]
    assert metrics["gate"] is gate


def test_hereda_la_verificacion_y_aplica_umbrales_vigentes():
    _, gate = _inherited_revenue_gate(_registry(0.132), ADR_CFG, "injected_backtest")
    assert gate["passed"] is True
    assert gate["metrics_source"].startswith("verification_run:real-ok")
    assert gate["revenue_wmape"] == pytest.approx(0.132)

    _, gate = _inherited_revenue_gate(_registry(0.167), ADR_CFG, "injected_backtest")
    assert gate["passed"] is False
    assert gate["reasons"] == ["WMAPE revenue 0.167 >= 0.150"]


def test_override_se_declara():
    cfg_o = {**ADR_CFG, "publish_override": "excepción aprobada"}
    _, gate = _inherited_revenue_gate(_registry(0.167), cfg_o, "injected_backtest")
    assert gate["passed"] is False
    assert gate["override_applied"] is True


def _eval_frame(dem: pd.DataFrame) -> pd.DataFrame:
    tot = dem.groupby(["property", "stay_date"], as_index=False)["rooms_sold"].sum()
    win = tot[(tot["stay_date"] >= "2025-05-01") & (tot["stay_date"] <= "2025-06-30")].copy()
    win["property"] = "CORIN"
    win["lead_days"] = 15
    win["forecast"] = win["rooms_sold"] * 1.05
    return win.rename(columns={"rooms_sold": "actual"})[
        ["property", "stay_date", "lead_days", "forecast", "actual"]
    ]


@pytest.mark.parametrize("rev_wmape,publica", [(0.10, True), (0.167, False), (None, False)])
def test_e2e_futuro_con_revenue_no_se_cae(cfg, tmp_path, rev_wmape, publica):  # noqa: F811
    cfg = replace(cfg, adr={**cfg.adr, "publish": True, "min_obs": 30})
    dem = _demand()
    reg_path = tmp_path / "registry.json"
    if rev_wmape is not None:
        reg_path.write_text(json.dumps(_registry(rev_wmape)), encoding="utf-8")
    result = run_end_to_end(
        demand=dem,
        capacity=_capacity(),
        pickup=_pickup(dem),
        run_dir=tmp_path / "futuro",
        config=cfg,
        cutoff=pd.Timestamp("2025-06-30"),
        actual=None,
        eval_frame=_eval_frame(dem),
        sample_data=True,
        registry_path=reg_path,
        run_mode="futuro",
    )
    allrows = result.forecast_table
    allrows = allrows[allrows["market_segment"] == "ALL"]
    assert bool(allrows["final_forecast_revenue"].notna().any()) == publica
    if publica:
        assert allrows["adr_forecast"].notna().any()
