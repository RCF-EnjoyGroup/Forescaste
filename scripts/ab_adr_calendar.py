"""A/B pre-registrado: candidatos de ADR con calendario (model-adr-revenue 7.5).

Brazos: A = [seasonal_naive, ets, sarimax] (actual); B = A + adr_ly_trend;
C = A + adr_gbm; D = A + ambos. Ablación: C' = A + adr_gbm sin pickup.
Pipeline de producción de ADR: folds de ADR (4 × 90 d) as-of el corte →
select_champion + select_per_property (sin histéresis) → build_adr_forecast
con rate_mix.csv recortado al corte. Métrica: WMAPE y sesgo de ADR en fechas
con RN real > 0. Criterios C1–C4 en openspec/changes/model-adr-revenue/tasks.md.

Uso: python -m scripts.ab_adr_calendar [--workers 4] [--out outputs/ab_adr_calendar]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

BASE = ["seasonal_naive", "ets", "sarimax"]
ARMS = {
    "A": BASE,
    "B": BASE + ["adr_ly_trend"],
    "C": BASE + ["adr_gbm"],
    "D": BASE + ["adr_ly_trend", "adr_gbm"],
    "C_sin_pickup": BASE + ["adr_gbm_nopick"],
}
ALL_MODELS = BASE + ["adr_ly_trend", "adr_gbm", "adr_gbm_nopick"]
WINDOWS = {
    "fin_de_ano_2025": (
        ("2025-12-15", "2026-01-05"),
        ["2025-09-16", "2025-10-16", "2025-11-15", "2025-12-01", "2025-12-14"],
    ),
    "semana_santa_2026": (
        ("2026-03-28", "2026-04-06"),
        ["2026-01-05", "2026-02-01", "2026-03-01", "2026-03-20"],
    ),
    "control_2026": (("2026-09-16", "2026-12-14"), ["2026-09-15"]),
}


def _patch_nopick():
    """Registra la ablación ``adr_gbm_nopick`` solo dentro del A/B."""
    from src.forecasting import adr_candidates as adr
    from src.forecasting import adr_model, core, run_real

    orig = core.fit_candidate

    def fit(model_name, dem_p, pick_p, c, horizon, curve_params=None, holiday_calendar=None):
        if model_name == "adr_gbm_nopick":
            art, level = adr.fit_gbm(dem_p, pick_p, pd.Timestamp(c), holiday_calendar, use_pickup=False)
            prop = str(dem_p["property"].iloc[0]) if len(dem_p) else "PORTFOLIO"
            return core.FittedCandidate(
                model_name=model_name, property=prop, fit_cutoff=pd.Timestamp(c),
                horizon=horizon, kind="adr", artifact=art,
                level=float(level) if np.isfinite(level) else 0.0,
                holiday_calendar=holiday_calendar,
            )
        return orig(model_name, dem_p, pick_p, c, horizon, curve_params, holiday_calendar)

    core.fit_candidate = fit
    run_real.fit_candidate = fit
    adr_model.fit_candidate = fit


def _context():
    from dataclasses import replace  # noqa: F401

    from src.config import load_config
    from src.features.events import load_events
    from src.features.holidays import calendar_with_events, holiday_calendar_from_config
    from src.forecasting.adr_model import load_rate_mix
    from src.forecasting.run_real import load_real_sources

    cfg = load_config()
    dem, cap, pick, *_ = load_real_sources()
    cal = holiday_calendar_from_config(
        cfg, int(dem["stay_date"].min().year), int(dem["stay_date"].max().year) + 1
    )
    ev = load_events(cfg.events_path)
    if ev is not None and cal is not None:
        cal = calendar_with_events(cal, ev)
    rev = (
        dem.dropna(subset=["room_revenue"])
        .groupby(["property", "stay_date"], as_index=False)[["room_revenue", "room_nights"]]
        .sum()
    )
    rev = rev.loc[rev["room_nights"] > 0].copy()
    dem_adr = pd.DataFrame({
        "property": rev["property"], "stay_date": rev["stay_date"],
        "room_nights": rev["room_revenue"] / rev["room_nights"],
    })
    rate_mix = load_rate_mix((cfg.adr or {}).get("rate_mix_path"))
    return cfg, dem_adr, pick, cal, rate_mix, rev


def run_cutoff(args):
    window_name, (w0, w1), cutoff = args
    _patch_nopick()
    from src.evaluation.selection import select_champion, select_per_property
    from src.forecasting.adr_model import build_adr_forecast
    from src.forecasting.run_real import FOLD_HORIZON, real_fold_metrics

    t0 = time.time()
    cfg, dem_adr, pick, cal, rate_mix, rev = _context()
    c = pd.Timestamp(cutoff)
    w0, w1 = pd.Timestamp(w0), pd.Timestamp(w1)
    curve_params = dict(cfg.pickup_curve)
    bench = dict(cfg.benchmark or {})
    folds, _, _ = real_fold_metrics(
        dem_adr, pick, c, horizon=int(bench.get("fold_horizon_days", FOLD_HORIZON)),
        n_folds=int(bench.get("n_folds", 4)), curve_params=curve_params,
        holiday_calendar=cal, models=ALL_MODELS,
    )
    props = sorted(dem_adr["property"].unique())
    selections = {}
    for arm, cands in ARMS.items():
        f = folds.loc[folds["model"].isin(cands)]
        default = select_champion(f, "model", "fold").champion
        sel = select_per_property(f, global_champion=default, incumbent=None)
        selections[arm] = {
            p: (sel.by_property.get(p, default) if sel.by_property.get(p, default) in cands else default)
            for p in props
        }
    horizon = int((w1 - c).days)
    rm = rate_mix.loc[rate_mix["stay_date"] <= c].copy() if rate_mix is not None else None
    needed = sorted({m for s in selections.values() for m in s.values()})
    preds = {}
    for m in needed:
        out, _ = build_adr_forecast(
            dem_adr.loc[dem_adr["stay_date"] <= c], pick, rm, c, horizon,
            curve_params, cal, model_by_property=m,
        )
        preds[m] = out.set_index(["property", "stay_date"])["adr_forecast"]
    act = rev.loc[(rev["stay_date"] >= max(w0, c + pd.Timedelta(days=1))) & (rev["stay_date"] <= w1)]
    rows = []
    for arm, s in selections.items():
        for r in act.itertuples(index=False):
            m = s.get(r.property)
            f = preds[m].get((r.property, r.stay_date), np.nan)
            rows.append({
                "window": window_name, "cutoff": cutoff, "arm": arm,
                "property": r.property, "stay_date": r.stay_date, "model": m,
                "adr_actual": r.room_revenue / r.room_nights, "adr_forecast": f,
                "rn_actual": r.room_nights,
            })
    fold_summary = (
        folds.loc[folds["property"] != "PORTFOLIO"]
        .groupby(["property", "model"])["wmape"].mean().reset_index()
        .assign(cutoff=cutoff, window=window_name)
    )
    print(f"  {window_name} corte {cutoff}: {time.time() - t0:.0f}s", flush=True)
    return pd.DataFrame(rows), selections, fold_summary


def _metrics(df):
    d = df.dropna(subset=["adr_forecast"])
    a, f = d["adr_actual"].to_numpy(), d["adr_forecast"].to_numpy()
    return {
        "wmape": float(np.abs(f - a).sum() / a.sum()) if len(a) else np.nan,
        "bias": float((f - a).sum() / a.sum()) if len(a) else np.nan,
        "n": int(len(a)), "n_missing": int(df["adr_forecast"].isna().sum()),
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default="outputs/ab_adr_calendar")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(w, rng, c) for w, (rng, cuts) in WINDOWS.items() for c in cuts]
    with ProcessPoolExecutor(args.workers) as ex:
        results = list(ex.map(run_cutoff, jobs))
    detail = pd.concat([r[0] for r in results], ignore_index=True)
    detail.to_csv(out / "detalle.csv", index=False)
    pd.concat([r[2] for r in results]).to_csv(out / "folds_wmape.csv", index=False)
    sels = {f"{j[0]}|{j[2]}": r[1] for j, r in zip(jobs, results)}
    (out / "selecciones.json").write_text(json.dumps(sels, indent=2), encoding="utf-8")

    hol = detail[detail["window"] != "control_2026"]
    ctl = detail[detail["window"] == "control_2026"]
    summary = {}
    for arm in ARMS:
        summary[arm] = {
            "feriados": _metrics(hol[hol["arm"] == arm]),
            "fin_de_ano": _metrics(hol[(hol["arm"] == arm) & (hol["window"] == "fin_de_ano_2025")]),
            "semana_santa": _metrics(hol[(hol["arm"] == arm) & (hol["window"] == "semana_santa_2026")]),
            "control": _metrics(ctl[ctl["arm"] == arm]),
            "por_propiedad_feriados": {
                p: _metrics(g)["wmape"] for p, g in hol[hol["arm"] == arm].groupby("property")
            },
        }
    a = summary["A"]
    for arm, s in summary.items():
        if arm == "A":
            continue
        c1 = s["feriados"]["wmape"] <= a["feriados"]["wmape"] * 0.85
        c2 = abs(s["feriados"]["bias"]) < abs(a["feriados"]["bias"])
        c3 = (s["control"]["wmape"] - a["control"]["wmape"] <= 0.01) and s["control"]["wmape"] < 0.25
        worst = max(
            (s["por_propiedad_feriados"].get(p, np.nan) - a["por_propiedad_feriados"].get(p, np.nan))
            for p in a["por_propiedad_feriados"]
        )
        c4 = bool(worst <= 0.05)
        s["criterios"] = {"C1": bool(c1), "C2": bool(c2), "C3": bool(c3), "C4": c4,
                          "peor_propiedad_pp": float(worst * 100)}
    (out / "resumen.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    for arm, s in summary.items():
        print(arm, "feriados", round(s["feriados"]["wmape"], 4), round(s["feriados"]["bias"], 4),
              "| fin_de_ano", round(s["fin_de_ano"]["wmape"], 4),
              "| ss", round(s["semana_santa"]["wmape"], 4),
              "| control", round(s["control"]["wmape"], 4), s.get("criterios", ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
