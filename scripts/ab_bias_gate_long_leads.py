"""A/B pre-registrado: gate de consistencia de la corrección de sesgo
(openspec bias-gate-long-leads).

Walk-forward de 4 ventanas: factores de los folds as-of T, aplicados a las
predicciones del modelo operativo para (T, T+90] (último fold del benchmark
as-of T+90). Brazos: base (0.75, decay 1.0), C50, R07, C50R07.

Uso: python -m scripts.ab_bias_gate_long_leads [--workers 3]
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

CUTS = ["2025-12-15", "2026-03-15", "2026-06-13", "2026-09-11", "2026-12-10"]
ARMS = {
    "base": {"min_consistency": 0.75, "fold_recency_decay": 1.0},
    "C50": {"min_consistency": 0.5, "fold_recency_decay": 1.0},
    "R07": {"min_consistency": 0.75, "fold_recency_decay": 0.7},
    "C50R07": {"min_consistency": 0.5, "fold_recency_decay": 0.7},
}
OUT = Path("outputs/ab_bias_gate_long_leads")


def folds_at(cut: str):
    from src.config import load_config
    from src.features.events import load_events
    from src.features.holidays import calendar_with_events, holiday_calendar_from_config
    from src.forecasting.run_real import load_real_sources, real_fold_metrics

    cache = OUT / f"folds_{cut}.pkl"
    if cache.exists():
        return pd.read_pickle(cache)
    cfg = load_config()
    dem, _, pick, *_ = load_real_sources()
    cal = holiday_calendar_from_config(
        cfg, int(dem["stay_date"].min().year), int(dem["stay_date"].max().year) + 1
    )
    ev = load_events(cfg.events_path)
    if ev is not None and cal is not None:
        cal = calendar_with_events(cal, ev)
    bench = dict(cfg.benchmark or {})
    c = pd.Timestamp(cut)
    folds, _, preds = real_fold_metrics(
        dem.loc[dem["stay_date"] <= c] if c < dem["stay_date"].max() else dem,
        pick, c, horizon=int(bench.get("fold_horizon_days", 90)),
        n_folds=int(bench.get("n_folds", 4)), curve_params=dict(cfg.pickup_curve),
        holiday_calendar=cal,
    )
    pd.to_pickle((folds, preds), cache)
    print(f"  folds {cut}: {len(preds)} predicciones", flush=True)
    return folds, preds


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(args.workers) as ex:
        results = dict(zip(CUTS, ex.map(folds_at, CUTS)))

    from src.config import load_config
    from src.evaluation.selection import select_champion, select_per_property
    from src.forecasting.core import apply_bias_factors, lead_bias_factors
    from src.forecasting.run_real import load_real_sources

    cfg = load_config()
    bias_cfg = dict((cfg.monitoring or {}).get("bias_correction") or {})
    dem, *_ = load_real_sources()
    rows = []
    for t, t_next in zip(CUTS[:-1], CUTS[1:]):
        folds, preds = results[t]
        f = folds.loc[folds["property"] != "PORTFOLIO"]
        champ = select_champion(f, "model", "fold").champion
        sel = select_per_property(f, global_champion=champ, incumbent=None)
        props = sorted(preds["property"].unique())
        model_by = {p: sel.by_property.get(p, champ) for p in props}
        _, nxt = results[t_next]
        last = nxt.loc[nxt["fold"] == nxt["fold"].max()].copy()
        win = last.loc[
            last.apply(lambda r: r["model"] == model_by.get(r["property"]), axis=1)
        ].copy()
        win["raw_forecast_rn"] = win["forecast"]
        for arm, knobs in ARMS.items():
            factors, _ = lead_bias_factors(
                preds, model_by, {}, dem.loc[dem["stay_date"] <= pd.Timestamp(t)],
                min_obs=int(bias_cfg.get("min_obs", 20)),
                shrinkage=int(bias_cfg.get("shrinkage", 30)),
                max_rel=float(bias_cfg.get("max_rel", 0.30)),
                pool_long_tail=bool(bias_cfg.get("pool_long_tail", False)),
                **knobs,
            )
            adj = apply_bias_factors(win, factors)
            rows.append(adj.assign(arm=arm, window=t, fc=adj["raw_forecast_rn"]))
    d = pd.concat(rows, ignore_index=True)
    d.to_csv(OUT / "detalle.csv", index=False)

    def met(g):
        a = g["actual"].sum()
        e = g["fc"] - g["actual"]
        return {"wmape": float(e.abs().sum() / a), "bias": float(e.sum() / a), "n": int(len(g))}

    summary = {}
    for arm in ARMS:
        x = d.loc[d["arm"] == arm]
        lg = x.loc[(x["lead_days"] >= 30) & (x["lead_days"] <= 89)]
        summary[arm] = {
            "total": met(x), "leads_30_89": met(lg),
            "por_propiedad_30_89": {p: met(g) for p, g in lg.groupby("property")},
            "por_ventana_30_89": {w: met(g) for w, g in lg.groupby("window")},
        }
    b = summary["base"]
    for arm in ARMS:
        if arm == "base":
            continue
        s = summary[arm]
        worst = max(
            s["por_propiedad_30_89"][p]["wmape"] - b["por_propiedad_30_89"][p]["wmape"]
            for p in b["por_propiedad_30_89"]
        )
        s["criterios"] = {
            "C1": s["leads_30_89"]["wmape"] <= b["leads_30_89"]["wmape"] - 0.005,
            "C2": s["total"]["wmape"] <= b["total"]["wmape"] + 0.001,
            "C3": worst <= 0.01,
            "C4": abs(s["leads_30_89"]["bias"]) <= abs(b["leads_30_89"]["bias"]),
            "peor_propiedad_pp": worst * 100,
        }
    (OUT / "resumen.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    for arm, s in summary.items():
        print(arm, "total", round(s["total"]["wmape"], 4), "| 30-89",
              round(s["leads_30_89"]["wmape"], 4), round(s["leads_30_89"]["bias"], 4), s.get("criterios", ""))
        print("    ", {p: round(v["wmape"], 3) for p, v in s["por_propiedad_30_89"].items()})


if __name__ == "__main__":
    main()
