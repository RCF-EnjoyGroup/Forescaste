"""Corrida end-to-end con segmentos y Room Revenue (tasks 3.1-3.4, 4.1-4.4)."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.config import load_config
from src.forecasting.runner import run_end_to_end
from src.monitoring.run_manifest import read_manifest

SEG_SHARE = {"Transient": 0.6, "Group": 0.4}
SEG_ADR = {"Transient": 120.0, "Group": 80.0}


def _demand(n=500, start="2025-01-01", seed=21):
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start, periods=n, freq="D")
    base = 60 + 10 * (dates.day_of_week >= 5) + 8 * np.sin(
        2 * np.pi * np.arange(n) / 365.25
    ) + rng.normal(0, 3, n)
    total = np.clip(base, 0, 90).round()
    rows = []
    for d, t in zip(dates, total):
        for seg, share in SEG_SHARE.items():
            rn = round(float(t) * share)
            rows.append(
                {
                    "property": "corin",
                    "stay_date": d,
                    "market_segment": seg,
                    "rooms_sold": rn,
                    "room_revenue": rn * SEG_ADR[seg],
                }
            )
    return pd.DataFrame(rows)


def _capacity(n=500, start="2025-01-01", cap=90):
    dates = pd.date_range(start, periods=n, freq="D")
    return pd.DataFrame(
        {"property": ["corin"] * n, "business_date": dates, "available_rooms": [cap] * n}
    )


def _pickup(demand: pd.DataFrame):
    rows = []
    rng = np.random.default_rng(22)
    final = demand.groupby(["stay_date", "market_segment"])["rooms_sold"].sum()
    for stay in sorted(demand["stay_date"].unique())[::10]:
        for lead in [90, 60, 30, 14, 7, 3, 1]:
            snap = stay - pd.Timedelta(days=lead)
            if snap > pd.Timestamp("2025-06-30"):
                continue
            for seg in SEG_SHARE:
                total = float(final.get((stay, seg), 10))
                booked = total * (1 - np.exp(-lead / 35)) + rng.normal(0, 1.0)
                rows.append(
                    {
                        "property": "corin",
                        "stay_date": stay,
                        "market_segment": seg,
                        "snapshot_date": snap,
                        "lead_days": lead,
                        "rooms_booked": max(booked, 0),
                    }
                )
    return pd.DataFrame(rows)


@pytest.fixture()
def cfg():
    base = load_config()
    return replace(
        base,
        segments={
            "enabled": True, "publish": True, "min_obs": 10, "min_rn": 10,
            "group_others": True, "unknown_policy": "others",
            "reconcile_clip": [0.5, 2.0],
        },
        revenue={"enabled": True, "candidates": []},
        adr={
            "enabled": True, "publish": False, "adr_wmape": 0.25,
            "revenue_wmape": 0.15, "min_obs": 10, "rate_mix_path": "",
        },
    )


def test_e2e_segmentos_y_revenue(cfg, tmp_path):
    cfg = replace(
        cfg,
        adr={**cfg.adr, "publish": True, "adr_wmape": 99.0, "revenue_wmape": 99.0},
    )
    dem = _demand()
    cap = _capacity()
    pick = _pickup(dem)
    result = run_end_to_end(
        demand=dem,
        capacity=cap,
        pickup=pick,
        run_dir=tmp_path / "run_seg",
        config=cfg,
        cutoff=pd.Timestamp("2025-06-30"),
        actual=dem.rename(columns={"rooms_sold": "room_nights"}),
        sample_data=True,
    )
    ft = result.forecast_table
    assert {"ALL", "Transient", "Group"} <= set(ft["market_segment"])

    # la suma de segmentos reconcilia con la fila total de cada fecha
    total = (
        ft[ft["market_segment"] == "ALL"]
        .set_index(["property", "stay_date"])["final_forecast_rn"]
    )
    segs = (
        ft[ft["market_segment"] != "ALL"]
        .groupby(["property", "stay_date"])["final_forecast_rn"].sum()
    )
    joined = pd.concat([total.rename("total"), segs.rename("segmentos")], axis=1).dropna()
    assert len(joined) > 0
    assert np.allclose(joined["total"], joined["segmentos"], atol=1e-6)

    # revenue: punto, banda monotónica y ADR implícito consistente
    allrows = ft[ft["market_segment"] == "ALL"]
    assert allrows["final_forecast_revenue"].notna().any()
    assert np.allclose(allrows["p50_revenue"], allrows["final_forecast_revenue"])
    assert (allrows["p10_revenue"] <= allrows["p50_revenue"] + 1e-6).all()
    assert (allrows["p50_revenue"] <= allrows["p90_revenue"] + 1e-6).all()
    implied = allrows["final_forecast_revenue"] / allrows["final_forecast_rn"].replace(0, np.nan)
    assert np.allclose(implied.dropna(), allrows["adr_forecast"].dropna())

    # dataset Power BI con área de segmento
    assert result.checks.powerbi_present
    assert not result.powerbi["segment"].empty

    # manifiesto: catálogo, brecha de reconciliación y revenue declarados
    # backtest extendido: revenue y segmento por lead, con no evaluables declarados
    bt = json.loads(
        Path(result.deliverables["backtesting_report"]).read_text(encoding="utf-8")
    )
    assert "adr" in bt and "by_segment" in bt
    assert "ADR" in str(bt["adr"].get("protocol", ""))
    assert isinstance(bt["by_segment"].get("not_evaluable"), list)

    manifest = read_manifest(result.manifest_path)
    assert manifest["segments"]["catalog"]
    assert "gap_pre_reconciliation" in manifest["segments"]["reconciliation"]
    assert manifest["revenue"]["enabled"]
def _fold_metrics(prop: str, scores: dict[str, float], n_folds: int = 4) -> pd.DataFrame:
    rows = []
    for fold in range(n_folds):
        for model, wmape in scores.items():
            rows.append(
                {
                    "model": model, "fold": fold, "property": prop,
                    "mape": wmape * 100, "wmape": wmape, "mae": wmape * 10,
                    "rmse": wmape * 12, "bias": 0.0,
                    "wmape_short": wmape, "wmape_long": wmape,
                }
            )
    return pd.DataFrame(rows)


def test_seleccion_por_target_y_por_segmento(cfg, tmp_path):
    """El campeón de revenue y el de cada segmento se seleccionan con sus
    propios folds y quedan declarados en el manifiesto (tasks 3.2, 4.2)."""
    dem = _demand()
    cap = _capacity()
    pick = _pickup(dem)
    seg_folds = pd.concat(
        [
            _fold_metrics("corin || Transient", {"pickup_curve": 0.50, "seasonal_naive": 0.02}),
            _fold_metrics("corin || Group", {"pickup_curve": 0.10, "seasonal_naive": 0.40}),
        ],
        ignore_index=True,
    )
    rev_folds = _fold_metrics("corin", {"pickup_curve": 0.50, "ets": 0.02})
    result = run_end_to_end(
        demand=dem,
        capacity=cap,
        pickup=pick,
        run_dir=tmp_path / "run_sel",
        config=cfg,
        cutoff=pd.Timestamp("2025-06-30"),
        actual=dem.rename(columns={"rooms_sold": "room_nights"}),
        sample_data=True,
        segment_fold_metrics=seg_folds,
        revenue_fold_metrics=rev_folds,
        adr_fold_metrics=rev_folds,
    )
    manifest = read_manifest(result.manifest_path)
    assert manifest["segments"]["model_by_segment"]["corin || Transient"] == "seasonal_naive"
    assert manifest["segments"]["model_by_segment"]["corin || Group"] == "pickup_curve"
    assert manifest["revenue"]["adr_model_by_property"]["corin"] == "ets"

def test_watchlist_detecta_propiedades_y_segmentos_fuera_de_umbral():
    prop = pd.DataFrame(
        {
            "property": ["MARINA", "SJOSL", "FIESTA"],
            "wmape": [0.333, 0.384, 0.056],
            "bias": [-0.168, -0.034, -0.035],
        }
    )
    seg = pd.DataFrame(
        {
            "market_segment": ["Contract", "Transient"],
            "wmape": [0.429, 0.180],
            "bias": [-0.143, -0.077],
        }
    )
    from src.forecasting.runner import build_accuracy_watchlist

    rows = build_accuracy_watchlist(prop, seg)
    keys = {(r["scope"], r["key"]) for r in rows}
    assert ("property", "MARINA") in keys  # WMAPE y bias
    assert ("property", "SJOSL") in keys   # WMAPE
    assert ("segment", "Contract") in keys  # WMAPE y bias
    assert ("property", "FIESTA") not in keys
    assert ("segment", "Transient") not in keys


def test_manifiesto_y_html_publican_watchlist(cfg, tmp_path):
    dem = _demand()
    cap = _capacity()
    pick = _pickup(dem)
    result = run_end_to_end(
        demand=dem,
        capacity=cap,
        pickup=pick,
        run_dir=tmp_path / "run_watch",
        config=cfg,
        cutoff=pd.Timestamp("2025-06-30"),
        actual=dem.rename(columns={"rooms_sold": "room_nights"}),
        sample_data=True,
    )
    manifest = read_manifest(result.manifest_path)
    assert isinstance(manifest["accuracy_watchlist"], list)
    html = (Path(result.manifest_path).parent / "report.html").read_text(encoding="utf-8")
    assert "Seguimiento de accuracy" in html

def test_puerta_de_publicacion(cfg, tmp_path):
    """Sin publicar, revenue/ADR quedan null; con puerta superada se pueblan."""
    dem, cap, pick = _demand(), _capacity(), None
    pick = _pickup(dem)

    def _run(name, adr_cfg):
        return run_end_to_end(
            demand=dem,
            capacity=cap,
            pickup=pick,
            run_dir=tmp_path / name,
            config=replace(cfg, adr=adr_cfg),
            cutoff=pd.Timestamp("2025-06-30"),
            actual=dem.rename(columns={"rooms_sold": "room_nights"}),
            sample_data=True,
        )

    shadow = _run("shadow", cfg.adr)
    ft = shadow.forecast_table
    assert ft["final_forecast_revenue"].isna().all()
    assert ft["adr_forecast"].isna().all()
    assert read_manifest(shadow.manifest_path)["revenue"]["gate"]["publish_configured"] is False
    html = (Path(shadow.manifest_path).parent / "report.html").read_text(encoding="utf-8")
    assert "modo sombra" in html
    assert "adr_champion" in shadow.powerbi["model"].columns

    public = _run(
        "public",
        {**cfg.adr, "publish": True, "adr_wmape": 99.0, "revenue_wmape": 99.0},
    )
    assert public.forecast_table["final_forecast_revenue"].notna().any()
    gate = read_manifest(public.manifest_path)["revenue"]["gate"]
    assert gate["passed"] is True

    override = _run(
        "override",
        {
            **cfg.adr,
            "publish": True,
            "publish_override": "negocio: publicar con puerta fallida",
        },
    )
    assert override.forecast_table["final_forecast_revenue"].notna().any()
    ogate = read_manifest(override.manifest_path)["revenue"]["gate"]
    assert ogate["passed"] is False
    assert ogate["override_applied"] is True
    assert "negocio" in ogate["override_reason"]

def test_registro_lectura_retrocompatible_adr():
    from src.monitoring.run_registry import RunRecord

    old = RunRecord(
        run_id="old", run_dir="x", mode="futuro", timestamp="2026-01-01T00:00:00+00:00",
        cutoff="2026-01-01", training_end="2026-01-01",
    ).to_dict()
    restored = RunRecord.from_dict(old)
    assert restored.adr_model_by_property == {}
    assert restored.adr_metrics == {}
    assert restored.rate_mix_source == ""
