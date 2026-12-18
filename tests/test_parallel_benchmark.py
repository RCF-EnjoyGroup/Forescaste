"""openspec parallel-benchmark: el benchmark en procesos da lo mismo que en serie."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.features.holidays import build_holiday_calendar
from src.forecasting.run_real import real_fold_metrics


def _datos():
    rng = np.random.default_rng(1)
    dem_rows, pick_rows = [], []
    for prop, nivel in (("A", 80), ("B", 40)):
        fechas = pd.date_range("2024-01-01", "2026-06-30", freq="D")
        rn = nivel + 15 * (fechas.day_of_week >= 4) + rng.normal(0, 5, len(fechas))
        dem_rows.append(pd.DataFrame({"property": prop, "stay_date": fechas, "room_nights": rn}))
        for d, r in zip(fechas[::3], rn[::3]):
            for lead in (1, 7, 30, 60, 90):
                pick_rows.append({
                    "property": prop, "stay_date": d,
                    "snapshot_date": d - pd.Timedelta(days=lead), "lead_days": lead,
                    "pickup_rn": float(r) * (1 - lead / 120),
                })
    return pd.concat(dem_rows, ignore_index=True), pd.DataFrame(pick_rows)


def test_benchmark_en_paralelo_identico_al_serial():
    dem, pick = _datos()
    cal = build_holiday_calendar(range(2024, 2027), ("CR", "US"), 4)
    kw = dict(horizon=30, n_folds=2, holiday_calendar=cal,
              models=["seasonal_naive", "pickup_curve", "lightgbm"])
    cutoff = pd.Timestamp("2026-05-31")
    serie = real_fold_metrics(dem, pick, cutoff, n_jobs=1, **kw)
    paralelo = real_fold_metrics(dem, pick, cutoff, n_jobs=2, **kw)
    assert len(serie[0]) > 0
    for a, b in zip(serie, paralelo):
        pd.testing.assert_frame_equal(a, b, check_exact=True)
