"""Capa de pronóstico por segmento (cambio add-segment-revenue-forecast).

Se apoya en el MISMO pipeline de candidatos (fit/predict) que el total:
cada segmento elegible corre su benchmark con folds propios y el campeón
seleccionado opera su forecast; los segmentos sin evidencia se reparten por
mix histórico as-of. El vector final se reconcilia al total publicado.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from src.config import EngineConfig
from src.evaluation.selection import select_per_property
from src.forecasting.core import build_forecasts
from src.forecasting.segments import (
    apply_unknown_policy,
    eligible_segments,
    latest_mix,
    mix_forecast,
    reconcile_segments,
    segment_catalog,
)

SEGMENT_SEP = " || "
SEGMENT_COL = "market_segment"


def _booked_by_segment(
    pickup: pd.DataFrame, cutoff: pd.Timestamp, segment_col: str = SEGMENT_COL
) -> pd.DataFrame:
    """On-the-books por (propiedad, estancia, segmento) al corte."""
    cols = ["property", "stay_date", segment_col, "current_booked_rn"]
    if pickup.empty or segment_col not in pickup.columns:
        return pd.DataFrame(columns=cols)
    work = pickup.loc[pd.to_datetime(pickup["snapshot_date"]) <= pd.Timestamp(cutoff)]
    if work.empty:
        return pd.DataFrame(columns=cols)
    work = work.sort_values(
        ["property", "stay_date", segment_col, "snapshot_date"]
    ).drop_duplicates(["property", "stay_date", segment_col], keep="last")
    return work[["property", "stay_date", segment_col, "pickup_rn"]].rename(
        columns={"pickup_rn": "current_booked_rn"}
    )


def build_segment_forecasts(
    *,
    history: pd.DataFrame,
    pickup: pd.DataFrame,
    total_forecast: pd.DataFrame,
    cutoff: pd.Timestamp,
    horizon_days: int,
    config: EngineConfig,
    champion: str,
    model_by_property: dict[str, str],
    curve_params: dict,
    holiday_calendar: Any = None,
    segment_fold_metrics: pd.DataFrame | None = None,
    previous_segment_models: dict[str, str] | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Pronostica los segmentos y los reconcilia al total de la propiedad.

    Returns
    -------
    (segment_rows, report):
        ``segment_rows`` con el mismo contrato de la tabla de forecast más
        ``market_segment``; vacío si el knob está apagado o no hay desglose.
        ``report`` queda listo para el manifiesto.
    """
    seg_cfg = dict(config.segments or {})
    report: dict = {
        "enabled": bool(seg_cfg.get("enabled", False)),
        "publish": bool(seg_cfg.get("publish", True)),
    }
    empty = pd.DataFrame()
    if not seg_cfg.get("enabled"):
        return empty, report
    if SEGMENT_COL not in history.columns:
        report["note"] = "fuente sin dimensión de segmento: no se calcula la capa"
        return empty, report
    n_segments = int(history[SEGMENT_COL].dropna().astype(str).nunique())
    if n_segments <= 1:
        report["note"] = "solo existe el segmento ALL: la capa no aporta desglose"
        return empty, report

    cutoff = pd.Timestamp(cutoff)
    catalog = segment_catalog(history)
    known = set(catalog)
    pick_work, unknown_info = apply_unknown_policy(
        pickup, known, policy=str(seg_cfg.get("unknown_policy", "others"))
    )
    report["catalog"] = catalog
    report["unknown_policy"] = unknown_info

    min_obs = int(seg_cfg.get("min_obs", 30))
    min_rn = int(seg_cfg.get("min_rn", 100))
    elig_by_prop: dict[str, list[str]] = {}
    for prop, g in history.groupby("property", sort=True):
        elig = eligible_segments(
            g, SEGMENT_COL, "room_nights", min_obs=min_obs, min_rn=min_rn
        )
        if elig:
            elig_by_prop[str(prop)] = elig
    report["eligible_by_property"] = elig_by_prop
    pairs = pd.DataFrame(
        [
            {"property": prop, SEGMENT_COL: seg}
            for prop, segs in elig_by_prop.items()
            for seg in segs
        ]
    )
    if pairs.empty:
        report["note"] = "ningún segmento supera la guarda de volumen: solo mix"
        usable: list[str] = []
        seg_pred = pd.DataFrame()
    else:
        dem_seg = history.merge(pairs, on=["property", SEGMENT_COL], how="inner").copy()
        dem_seg["property"] = (
            dem_seg["property"].astype(str) + SEGMENT_SEP + dem_seg[SEGMENT_COL].astype(str)
        )
        pick_seg = pick_work.merge(pairs, on=["property", SEGMENT_COL], how="inner").copy()
        pick_seg["property"] = (
            pick_seg["property"].astype(str) + SEGMENT_SEP + pick_seg[SEGMENT_COL].astype(str)
        )
        usable = sorted(set(dem_seg["property"]) & set(pick_seg["property"]))
        dem_seg = dem_seg.loc[dem_seg["property"].isin(usable)]
        pick_seg = pick_seg.loc[pick_seg["property"].isin(usable)]
        model_by_key: dict[str, str] = {}
        selection_fallback: dict[str, str] = {}
        if segment_fold_metrics is not None and len(segment_fold_metrics):
            sel = select_per_property(
                segment_fold_metrics,
                global_champion=champion,
                incumbent=previous_segment_models,
            )
            model_by_key = {k: sel.by_property.get(k, champion) for k in usable}
            selection_fallback = dict(sel.property_fallback)
        else:
            model_by_key = {
                k: model_by_property.get(k.split(SEGMENT_SEP)[0], champion)
                for k in usable
            }
            selection_fallback = {
                k: "sin folds de segmento: opera el campeón de la propiedad"
                for k in usable
            }
        report["model_by_segment"] = model_by_key
        report["selection_fallback"] = selection_fallback
        seg_pred, _fitted, seg_blend = build_forecasts(
            model_by_key,
            dem_seg,
            pick_seg,
            cutoff,
            horizon_days,
            curve_params,
            holiday_calendar,
            fold_metrics=segment_fold_metrics,
        )
        if not seg_pred.empty:
            split = seg_pred["property"].astype(str).str.split(SEGMENT_SEP, regex=False)
            seg_pred["property"] = split.str[0]
            seg_pred[SEGMENT_COL] = split.str[1]
            seg_pred["segment_raw_rn"] = pd.to_numeric(
                seg_pred["raw_forecast_rn"], errors="coerce"
            )
            seg_pred["segment_forecast_rn"] = seg_pred["segment_raw_rn"]
            seg_pred["model_name"] = seg_pred["model_name"].astype(str)
        report["n_segment_series"] = int(len(usable))
        report["n_segment_blends"] = int(len(seg_blend or {}))

    booked = _booked_by_segment(pick_work, cutoff)
    mix = latest_mix(history, cutoff, SEGMENT_COL, "room_nights", "property", "stay_date")
    mix_fc = mix_forecast(total_forecast, mix)
    mix_fc["segment_raw_rn"] = mix_fc["segment_forecast_rn"]
    mix_fc["_key"] = (
        mix_fc["property"].astype(str) + SEGMENT_SEP + mix_fc[SEGMENT_COL].astype(str)
    )
    if usable:
        mix_fc = mix_fc.loc[~mix_fc["_key"].isin(usable)].copy()
    mix_fc["model_name"] = (
        mix_fc["property"].map(model_by_property).fillna(champion) + "+mix"
    )
    mix_fc = mix_fc.merge(
        booked, on=["property", "stay_date", SEGMENT_COL], how="left"
    )
    report["n_mix_rows"] = int(len(mix_fc))
    report["fallback_mix_segments"] = sorted(
        set(mix_fc[SEGMENT_COL].dropna().astype(str))
    )

    cols = [
        "property", "stay_date", SEGMENT_COL, "segment_raw_rn",
        "segment_forecast_rn", "current_booked_rn", "model_name",
    ]
    pieces = []
    if usable and not seg_pred.empty:
        pieces.append(seg_pred[cols])
    if not mix_fc.empty:
        pieces.append(mix_fc[cols])
    if not pieces:
        report["note"] = "sin filas de segmento para reconciliar"
        return empty, report
    raw_all = pd.concat(pieces, ignore_index=True)
    raw_all = raw_all.drop_duplicates(
        subset=["property", "stay_date", SEGMENT_COL], keep="first"
    )
    raw_all["current_booked_rn"] = pd.to_numeric(
        raw_all["current_booked_rn"], errors="coerce"
    ).fillna(0.0)
    reconciled, recon_report = reconcile_segments(
        raw_all,
        total_forecast,
        clip=tuple(seg_cfg.get("reconcile_clip") or (0.5, 2.0)),
    )
    report["reconciliation"] = recon_report

    tot = total_forecast[
        [
            "property", "stay_date", "capacity", "lead_days",
            "p10_forecast", "p50_forecast", "p90_forecast",
            "forecast_date", "forecast_run_timestamp", "model_version",
        ]
    ].rename(
        columns={
            "p10_forecast": "_p10_total",
            "p50_forecast": "_p50_total",
            "p90_forecast": "_p90_total",
        }
    )
    out = reconciled.merge(tot, on=["property", "stay_date"], how="left")
    p50 = pd.to_numeric(out["_p50_total"], errors="coerce")
    ratio10 = (
        pd.to_numeric(out["_p10_total"], errors="coerce") / p50.where(p50 > 0)
    ).fillna(1.0)
    ratio90 = (
        pd.to_numeric(out["_p90_total"], errors="coerce") / p50.where(p50 > 0)
    ).fillna(1.0)
    out["raw_forecast_rn"] = out["segment_raw_rn"]
    out["final_forecast_rn"] = out["segment_forecast_rn"]
    out["p50_forecast"] = out["segment_forecast_rn"]
    out["p10_forecast"] = (out["segment_forecast_rn"] * ratio10).clip(lower=0.0)
    out["p90_forecast"] = (out["segment_forecast_rn"] * ratio90).clip(lower=0.0)
    out["segment_rn_share"] = (
        out["segment_forecast_rn"] / p50.where(p50 > 0)
    )
    out["expected_pickup_rn"] = (
        out["segment_forecast_rn"] - out["current_booked_rn"]
    )
    out["forecast_occupancy"] = np.nan
    out = out.sort_values(["property", "stay_date", SEGMENT_COL]).reset_index(drop=True)
    report["n_rows"] = int(len(out))
    return out, report