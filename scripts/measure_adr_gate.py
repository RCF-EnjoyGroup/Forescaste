"""Medir el efecto de la corrección de bias del ADR en la puerta."""
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import load_config
from src.evaluation.metrics import compute_metrics
from src.features.holidays import holiday_calendar_from_config
from src.forecasting.constraints import apply_capacity_constraint
from src.forecasting.core import build_forecasts, fit_candidate, predict_candidate
from src.forecasting.run_real import load_real_sources, real_fold_metrics
from src.forecasting.runner import _adr_bias_factors
from src.monitoring.run_manifest import read_manifest

ROOT = Path(__file__).resolve().parent.parent
cfg = load_config()
dem, cap, pick, _, _ = load_real_sources()
cutoff = pd.Timestamp(dem["stay_date"].max()) - pd.Timedelta(days=90)
horizon = 90
dates = pd.date_range(cutoff + pd.Timedelta(days=1), periods=horizon, freq="D")
print("ventana:", dates.min().date(), dates.max().date(), flush=True)

dem_total = dem.groupby(["property", "stay_date"], as_index=False)[["room_nights", "room_revenue"]].sum()
pick_total = pick.groupby(["property", "stay_date", "snapshot_date", "lead_days"], as_index=False)["pickup_rn"].sum()
rev = dem_total.loc[dem_total["room_nights"] > 0]
adr_series = pd.DataFrame({
    "property": rev["property"], "stay_date": rev["stay_date"],
    "room_nights": rev["room_revenue"] / rev["room_nights"],
})
cal = holiday_calendar_from_config(cfg, min_year=2025, max_year=2027)

print("folds ADR...", flush=True)
folds, _, preds = real_fold_metrics(
    adr_series, pick_total, cutoff, horizon=90, n_folds=2,
    curve_params=dict(cfg.pickup_curve), holiday_calendar=cal,
)
candidates = list(cfg.adr["candidates"])
factors = _adr_bias_factors(
    preds, candidates,
    min_obs=int(cfg.adr["bias_correction"].get("min_obs", 20)),
    shrinkage=int(cfg.adr["bias_correction"].get("shrinkage", 20)),
    max_rel=float(cfg.adr["bias_correction"].get("max_rel", 0.15)),
)
print("factores:", {k: round(v, 4) for k, v in factors.items()}, flush=True)

model_by_property = dict(
    read_manifest(ROOT / "outputs/runs/real-20261209-1405/run_manifest.json")
    .get("hyperparameters", {}).get("per_property") or {}
)
print("forecast RN...", flush=True)
raw, _, _ = build_forecasts(
    model_by_property, dem_total, pick_total, cutoff, horizon,
    dict(cfg.pickup_curve), cal,
)
cap_daily = cap.dropna(subset=["capacity"]).groupby(["property", "stay_date"], as_index=False)["capacity"].max()
raw = raw.merge(cap_daily, on=["property", "stay_date"], how="left")
prop_cap = cap.loc[cap["stay_date"] <= cutoff].groupby("property")["capacity"].median()
raw["capacity"] = raw["capacity"].fillna(raw["property"].map(prop_cap)).fillna(100.0)
constrained, _ = apply_capacity_constraint(raw)
rn = constrained.set_index(["property", "stay_date"])["final_forecast_rn"]

print("forecast ADR...", flush=True)
adr_preds = []
for prop, g in adr_series.groupby("property"):
    fitted = fit_candidate("seasonal_naive", g, pick_total[pick_total.property == prop], cutoff, horizon, dict(cfg.pickup_curve), cal)
    pr = predict_candidate(fitted, pick_total[pick_total.property == prop], dates)
    adr_preds.append(pr[["stay_date", "raw_forecast_rn"]].assign(property=prop).rename(columns={"raw_forecast_rn": "adr"}))
adr_fc = pd.concat(adr_preds).set_index(["property", "stay_date"])["adr"]

frame = pd.DataFrame({"rn": rn, "adr": adr_fc}).dropna()
frame = frame.join(
    dem_total.set_index(["property", "stay_date"])[["room_nights", "room_revenue"]].rename(
        columns={"room_nights": "actual_rn", "room_revenue": "actual_rev"}
    )
).dropna()
frame = frame.loc[frame["actual_rn"] > 0]
frame["rev"] = frame["rn"] * frame["adr"]
frame["rev_corr"] = frame["rn"] * frame["adr"] * frame.index.get_level_values("property").map(factors).fillna(1.0)
frame["adr_corr"] = frame["adr"] * frame.index.get_level_values("property").map(factors).fillna(1.0)

for label, a, f in [
    ("ADR sin corregir", frame["actual_rev"] / frame["actual_rn"], frame["adr"]),
    ("ADR corregido", frame["actual_rev"] / frame["actual_rn"], frame["adr_corr"]),
    ("RR sin corregir", frame["actual_rev"], frame["rev"]),
    ("RR corregido", frame["actual_rev"], frame["rev_corr"]),
]:
    m = compute_metrics(a, f)
    print(f"{label}: WMAPE={m.wmape:.4f} bias={m.bias:.4f} n={m.n_obs}", flush=True)