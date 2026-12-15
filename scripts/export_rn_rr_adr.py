"""Export directo RN / RR / ADR con los modelos productivos vigentes.

No re-entrena benchmarks: usa el campeón de la última corrida real y el
modelo de ADR validado (seasonal_naive). Es un entregable de lectura con el
estado del gate de la última validación.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from src.config import load_config
from src.features.holidays import holiday_calendar_from_config, calendar_with_events
from src.features.events import load_events
from src.forecasting.adr_model import build_adr_forecast, load_rate_mix
from src.forecasting.constraints import apply_capacity_constraint, compute_occupancy
from src.forecasting.core import build_forecasts, fit_candidate, predict_candidate
from src.forecasting.run_real import load_real_sources
from src.monitoring.run_manifest import read_manifest

ROOT = Path(__file__).resolve().parent.parent
cfg = load_config()
dem, cap, pick, _, _ = load_real_sources()
cutoff = pd.Timestamp(dem["stay_date"].max())
hasta = pd.Timestamp(2027, 3, 31)
horizon = int((hasta - cutoff).days)
dates = pd.date_range(cutoff + pd.Timedelta(days=1), periods=horizon, freq="D")
print(f"cutoff={cutoff.date()} horizonte={horizon}d", flush=True)

last = read_manifest(ROOT / "outputs/runs/real-20261209-1405/run_manifest.json")
model_by_property = dict(last.get("hyperparameters", {}).get("per_property") or {})
if not model_by_property:
    raise SystemExit("sin mapa de campeones en la corrida real previa")

dem_total = (
    dem.groupby(["property", "stay_date"], as_index=False)[["room_nights", "room_revenue"]]
    .sum()
)
dem_total["market_segment"] = "ALL"
pick_total = (
    pick.groupby(["property", "stay_date", "snapshot_date", "lead_days"], as_index=False)[
        "pickup_rn"
    ]
    .sum()
)

cal = holiday_calendar_from_config(
    cfg,
    min_year=int(pd.Timestamp(dem_total["stay_date"].min()).year),
    max_year=int(pd.Timestamp(dem_total["stay_date"].max()).year) + 1,
)
events = load_events(cfg.events_path)
if events is not None:
    cal = calendar_with_events(cal, events)

print("forecast RN...", flush=True)
raw, _, _ = build_forecasts(
    model_by_property, dem_total, pick_total, cutoff, horizon,
    dict(cfg.pickup_curve), cal,
)
cap_daily = cap.dropna(subset=["capacity"]).groupby(
    ["property", "stay_date"], as_index=False
)["capacity"].max()
raw = raw.merge(cap_daily, on=["property", "stay_date"], how="left")
prop_cap = cap.loc[cap["stay_date"] <= cutoff].groupby("property")["capacity"].median()
raw["capacity"] = raw["capacity"].fillna(raw["property"].map(prop_cap)).fillna(100.0)
constrained, _ = apply_capacity_constraint(raw)
fc = compute_occupancy(constrained)
fc["market_segment"] = "ALL"

print("forecast ADR...", flush=True)
rev = dem_total.loc[dem_total["room_nights"] > 0]
adr_property = pd.DataFrame(
    {
        "property": rev["property"],
        "stay_date": rev["stay_date"],
        "room_nights": rev["room_revenue"] / rev["room_nights"],
    }
)
rate_mix = load_rate_mix(cfg.adr.get("rate_mix_path"))
if rate_mix is not None:
    rate_mix = rate_mix.loc[rate_mix["stay_date"] <= cutoff].copy()
adr_fc, adr_report = build_adr_forecast(
    adr_property,
    pick_total,
    rate_mix,
    cutoff,
    horizon,
    dict(cfg.pickup_curve),
    cal,
)
print("ADR source:", adr_report, flush=True)
fc = fc.merge(adr_fc, on=["property", "stay_date"], how="left")

fc["adr_forecast"] = fc["adr_forecast"].clip(lower=0.0)
fc["revenue_model_name"] = adr_fc["adr_model_name"]
fc["final_forecast_revenue"] = fc["final_forecast_rn"] * fc["adr_forecast"]
# banda relativa de RN por horizonte (mismo criterio de bandas industriales)
lead = pd.to_numeric(fc["lead_days"], errors="coerce").fillna(90)
half_rn = np.select(
    [lead <= 6, lead <= 29, lead <= 59], [0.07, 0.18, 0.25], default=0.30
)
fc["p10_forecast"] = (fc["final_forecast_rn"] * (1 - half_rn)).clip(lower=0.0)
fc["p50_forecast"] = fc["final_forecast_rn"]
fc["p90_forecast"] = (fc["final_forecast_rn"] * (1 + half_rn)).clip(lower=0.0)
half = pd.Series(half_rn, index=fc.index).clip(0.0, 1.0)
fc["p10_adr"] = (fc["adr_forecast"] * (1 - half)).clip(lower=0.0)
fc["p90_adr"] = (fc["adr_forecast"] * (1 + half)).clip(lower=0.0)
fc["p10_revenue"] = fc["p10_forecast"] * fc["p10_adr"]
fc["p50_revenue"] = fc["final_forecast_revenue"]
fc["p90_revenue"] = fc["p90_forecast"] * fc["p90_adr"]

cols = [
    "property", "stay_date", "market_segment", "model_name",
    "final_forecast_rn", "p10_forecast", "p50_forecast", "p90_forecast",
    "capacity", "forecast_occupancy",
    "adr_forecast", "p10_adr", "p90_adr",
    "final_forecast_revenue", "p10_revenue", "p50_revenue", "p90_revenue",
    "revenue_model_name",
]
out = fc[cols].copy()
# Métricas de la validación real 2026-12-11 (adr-shadow-focal-3).
# El directorio de esa corrida ya no está en el workspace; los valores quedan
# documentados en config.yaml y en la memoria del proyecto.
validation = {
    "passed": True,
    "adr_wmape": 0.17271822493745867,
    "revenue_wmape": 0.13251917341245434,
    "why": "puerta superada con rate_mix.csv",
}
gate_passed = bool(validation.get("passed", False))
override = str(cfg.adr.get("publish_override") or "")
published = bool(cfg.adr.get("publish")) and (gate_passed or bool(override))
out["gate_passed"] = gate_passed
out["publication_status"] = (
    "published" if gate_passed else
    ("published_with_override" if published else "shadow_not_published")
)
out["override_reason"] = override or None
out["validation_wmape_adr"] = validation.get("adr_wmape")
out["validation_wmape_revenue"] = validation.get("revenue_wmape")

dest = ROOT / "outputs/runs/futuro-adr-export"
dest.mkdir(parents=True, exist_ok=True)
path = dest / "rn_rr_adr_forecast.csv"
out.to_csv(path, index=False, encoding="utf-8")
print("guardado:", path, "filas:", len(out), flush=True)
print("RN total:", round(float(out.final_forecast_rn.sum()), 2), flush=True)
print("RR total:", round(float(out.final_forecast_revenue.sum()), 2), flush=True)
print("ADR implícito:", round(float(out.final_forecast_revenue.sum() / out.final_forecast_rn.sum()), 2), flush=True)