import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.config import load_config
from src.evaluation.metrics import compute_metrics
from src.forecasting.constraints import apply_capacity_constraint
from src.forecasting.core import build_forecasts, fit_candidate, predict_candidate
from src.forecasting.run_real import load_real_sources
from src.features.holidays import holiday_calendar_from_config
from src.monitoring.run_manifest import read_manifest

ROOT = Path(__file__).resolve().parent.parent
cfg = load_config()
dem, cap, pick, _, _ = load_real_sources()
cutoff = pd.Timestamp(dem["stay_date"].max()) - pd.Timedelta(days=90)
dates = pd.date_range(cutoff + pd.Timedelta(days=1), periods=90, freq="D")
dem_total = dem.groupby(["property","stay_date"], as_index=False)[["room_nights","room_revenue"]].sum()
pick_total = pick.groupby(["property","stay_date","snapshot_date","lead_days"], as_index=False)["pickup_rn"].sum()
rev = dem_total.loc[dem_total["room_nights"] > 0]
adr = pd.DataFrame({"property": rev["property"], "stay_date": rev["stay_date"],
                    "room_nights": rev["room_revenue"]/rev["room_nights"]})
cal = holiday_calendar_from_config(cfg, min_year=2025, max_year=2027)
models = dict(read_manifest(ROOT/"outputs/runs/real-20261209-1405/run_manifest.json").get("hyperparameters",{}).get("per_property") or {})
raw,_,_ = build_forecasts(models, dem_total, pick_total, cutoff, 90, dict(cfg.pickup_curve), cal)
cap_daily = cap.dropna(subset=["capacity"]).groupby(["property","stay_date"], as_index=False)["capacity"].max()
raw = raw.merge(cap_daily, on=["property","stay_date"], how="left")
prop_cap = cap.loc[cap["stay_date"]<=cutoff].groupby("property")["capacity"].median()
raw["capacity"] = raw["capacity"].fillna(raw["property"].map(prop_cap)).fillna(100.0)
con,_ = apply_capacity_constraint(raw)
rn = con.set_index(["property","stay_date"])["final_forecast_rn"]
act = dem_total.set_index(["property","stay_date"])[["room_nights","room_revenue"]].rename(columns={"room_nights":"actual_rn","room_revenue":"actual_rev"})

for model in ["seasonal_naive", "ets", "sarimax"]:
    preds=[]
    for prop,g in adr.groupby("property"):
        fitted = fit_candidate(model, g, pick_total[pick_total.property==prop], cutoff, 90, dict(cfg.pickup_curve), cal)
        pr = predict_candidate(fitted, pick_total[pick_total.property==prop], dates)
        preds.append(pr[["stay_date","raw_forecast_rn"]].assign(property=prop).rename(columns={"raw_forecast_rn":"adr"}))
    ad = pd.concat(preds).set_index(["property","stay_date"])["adr"]
    f = pd.DataFrame({"rn":rn,"adr":ad}).dropna().join(act).dropna()
    f = f.loc[f.actual_rn>0]
    f["rev"]=f.rn*f.adr
    mrev=compute_metrics(f.actual_rev,f.rev)
    mad=compute_metrics(f.actual_rev/f.actual_rn,f.adr)
    factor = 1.0 / (1.0 + mrev.bias) if mrev.bias > -1 else 1.0
    mcorr = compute_metrics(f.actual_rev, f.rev * factor)
    print(f"{model}: RR WMAPE={mrev.wmape:.4f} bias={mrev.bias:.4f} factor={factor:.4f} -> corregido WMAPE={mcorr.wmape:.4f} bias={mcorr.bias:.4f} | ADR WMAPE={mad.wmape:.4f} bias={mad.bias:.4f}")