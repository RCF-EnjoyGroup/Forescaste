import sys
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.config import load_config
from src.evaluation.metrics import compute_metrics
from src.forecasting.core import fit_candidate, predict_candidate
from src.forecasting.run_real import load_real_sources
from src.features.holidays import holiday_calendar_from_config

cfg = load_config()
dem, cap, pick, _, _ = load_real_sources()
cutoff = pd.Timestamp(dem["stay_date"].max()) - pd.Timedelta(days=90)
c = cutoff  # mismo corte que la corrida de verificación
dates = pd.date_range(cutoff + pd.Timedelta(days=1), periods=90, freq="D")
rev = (
    dem.dropna(subset=["room_revenue"])
    .groupby(["property", "stay_date"], as_index=False)[["room_nights", "room_revenue"]]
    .sum()
)
rev = rev.loc[rev["room_nights"] > 0]
adr = pd.DataFrame({
    "property": rev["property"], "stay_date": rev["stay_date"],
    "room_nights": rev["room_revenue"] / rev["room_nights"],
})
cal = holiday_calendar_from_config(cfg, min_year=2025, max_year=2027)

for model in ["seasonal_naive", "ets", "sarimax", "pickup_curve"]:
    preds, acts = [], []
    ok = True
    for prop, g in adr.groupby("property"):
        p = pick[pick.property == prop]
        try:
            fitted = fit_candidate(model, g, p, c, 90, dict(cfg.pickup_curve), cal)
            pr = predict_candidate(fitted, p, dates)
        except Exception as e:
            print(model, prop, "ERROR", e)
            ok = False
            break
        s = pd.Series(pr["raw_forecast_rn"].to_numpy(), index=dates)
        a = g.set_index("stay_date")["room_nights"].reindex(dates)
        mask = a.notna() & s.notna()
        preds.extend(s[mask].tolist())
        acts.extend(a[mask].tolist())
    if ok and preds:
        m = compute_metrics(acts, preds)
        print(f"{model}: WMAPE={m.wmape:.4f} bias={m.bias:.4f} n={m.n_obs}")