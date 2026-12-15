# -*- coding: utf-8 -*-
"""A/B walk-forward del ajuste por ritmo de reservas (pace YoY) de la curva
de pickup (openspec 2026-12-15-pickup-pace-adjustment).

Aísla el efecto del knob sobre la curva de pickup: para cada corte semanal
de la ventana evaluable, entrena `pickup_curve` as-of (datos <= corte) con
el knob OFF y ON, pronostica 90 días y compara contra los reales ya
materializados. Solo leads >= min_lead (a lead corto el knob no actúa por
construcción). Sin piso/techo ni corrección de bias: mide la curva, no el
pipeline completo (la corrida real de verificación cubre eso).

Criterios pre-registrados (escritos antes de ejecutar):
  C1. WMAPE agregado (leads >= 30, propiedades con factor medible) baja
      al menos 0.5 pp con el knob ON.
  C2. Ninguna propiedad con factor medible empeora su WMAPE (leads >= 30)
      en más de 1.0 pp.
  C3. |bias| agregado (leads >= 30) no empeora.
  C4. Leads < 30 idénticos entre brazos (control de construcción).
  Se activa por defecto solo si C1-C4 se cumplen.

Uso:  python -X utf8 scripts/ab_pickup_pace.py [inicio] [fin]
      (default: cortes semanales 2026-06-15 .. 90 días antes del último real)
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import load_config  # noqa: E402
from src.forecasting.core import (  # noqa: E402
    PACE_DEFAULTS,
    fit_candidate,
    pace_factor,
    predict_candidate,
)
from src.forecasting.run_real import load_real_sources  # noqa: E402

HORIZON = 90


def _metricas(df: pd.DataFrame, col: str) -> dict:
    err = df[col] - df["actual"]
    tot = df["actual"].sum()
    return {
        "wmape": float(err.abs().sum() / tot) if tot else float("nan"),
        "bias": float(err.sum() / tot) if tot else float("nan"),
        "n": int(len(df)),
    }


def main() -> int:
    cfg = load_config()
    base_params = {
        k: v for k, v in dict(cfg.pickup_curve).items() if k != "pace_adjustment"
    }
    pace_cfg = {**PACE_DEFAULTS, **(cfg.pickup_curve.get("pace_adjustment") or {})}
    pace_cfg["enabled"] = True
    min_lead = int(pace_cfg["min_lead"])

    dem, _cap, pick, _, _ = load_real_sources()
    last_real = pd.Timestamp(dem["stay_date"].max())
    inicio = pd.Timestamp(sys.argv[1]) if len(sys.argv) > 1 else pd.Timestamp("2026-06-15")
    fin = (
        pd.Timestamp(sys.argv[2]) if len(sys.argv) > 2
        else last_real - pd.Timedelta(days=HORIZON)
    )
    cortes = pd.date_range(inicio, fin, freq="7D")
    actual = (
        dem.groupby(["property", "stay_date"], as_index=False)["room_nights"].sum()
        .rename(columns={"room_nights": "actual"})
    )

    filas, factores = [], []
    for c in cortes:
        for prop in sorted(dem["property"].unique()):
            dem_p = dem.loc[dem["property"] == prop]
            pick_p = pick.loc[pick["property"] == prop]
            f, det = pace_factor(
                pick_p.loc[pick_p["snapshot_date"] <= c], prop, c, pace_cfg
            )
            factores.append({"cutoff": c, "property": prop, **det})
            dates = pd.date_range(c + pd.Timedelta(days=1), periods=HORIZON, freq="D")
            off = fit_candidate("pickup_curve", dem_p, pick_p, c, HORIZON,
                                curve_params=dict(base_params))
            on = fit_candidate(
                "pickup_curve", dem_p, pick_p, c, HORIZON,
                curve_params={**base_params, "pace_adjustment": pace_cfg},
            )
            p_off = predict_candidate(off, pick_p, dates)
            p_on = predict_candidate(on, pick_p, dates)
            out = pd.DataFrame({
                "cutoff": c, "property": prop, "stay_date": dates,
                "lead": (dates - c).days, "off": p_off["raw_forecast_rn"].to_numpy(),
                "on": p_on["raw_forecast_rn"].to_numpy(), "factor": on.pace_factor,
            })
            filas.append(out)
    res = pd.concat(filas).merge(actual, on=["property", "stay_date"], how="inner")
    res = res.loc[res["stay_date"] <= last_real]
    fac = pd.DataFrame(factores)

    print("=" * 78)
    print(f"Cortes: {len(cortes)} ({cortes.min().date()} .. {cortes.max().date()}), "
          f"horizonte {HORIZON}d, leads >= {min_lead}")
    print("=" * 78)
    resumen_fac = fac.groupby("property").agg(
        cortes_medibles=("reason", lambda s: int((s == "ok").sum())),
        factor_medio=("factor", "mean"), factor_min=("factor", "min"),
        factor_max=("factor", "max"),
    )
    print(resumen_fac.round(3).to_string())

    corto = res.loc[res["lead"] < min_lead]
    largo = res.loc[res["lead"] >= min_lead]
    medibles = resumen_fac.index[resumen_fac["cortes_medibles"] > 0]
    largo_m = largo.loc[largo["property"].isin(medibles)]

    a, b = _metricas(largo_m, "off"), _metricas(largo_m, "on")
    print()
    print(f"Leads >= {min_lead}, propiedades medibles {list(medibles)}:")
    print(f"  OFF wmape {a['wmape']:.4f} bias {a['bias']:+.4f} (n={a['n']})")
    print(f"  ON  wmape {b['wmape']:.4f} bias {b['bias']:+.4f}")
    por_prop = []
    for prop, g in largo_m.groupby("property"):
        x, y = _metricas(g, "off"), _metricas(g, "on")
        por_prop.append({"property": prop, "wmape_off": x["wmape"], "wmape_on": y["wmape"],
                         "bias_off": x["bias"], "bias_on": y["bias"], "n": x["n"]})
    por_prop = pd.DataFrame(por_prop)
    print(por_prop.round(4).to_string(index=False))
    por_lead = []
    for band, g in largo_m.groupby(pd.cut(largo_m["lead"], [29, 59, 89, 200])):
        x, y = _metricas(g, "off"), _metricas(g, "on")
        por_lead.append({"lead": str(band), "wmape_off": x["wmape"],
                         "wmape_on": y["wmape"], "bias_off": x["bias"],
                         "bias_on": y["bias"], "n": x["n"]})
    print(pd.DataFrame(por_lead).round(4).to_string(index=False))

    checks = {
        "C1 WMAPE agregado baja >= 0.5 pp": (a["wmape"] - b["wmape"]) >= 0.005,
        "C2 ninguna propiedad empeora > 1.0 pp": bool(
            ((por_prop["wmape_on"] - por_prop["wmape_off"]) <= 0.01).all()
        ),
        "C3 |bias| agregado no empeora": abs(b["bias"]) <= abs(a["bias"]) + 1e-9,
        "C4 leads cortos idénticos": bool(np.allclose(corto["off"], corto["on"])),
    }
    print()
    print("VEREDICTO contra criterios pre-registrados")
    for k, ok in checks.items():
        print(f"  [{'OK  ' if ok else 'FALLA'}] {k}")
    print("  DECISION:", "activar por default" if all(checks.values())
          else "MANTENER default enabled=false")
    out_dir = Path("outputs") / "ab_pickup_pace"
    out_dir.mkdir(parents=True, exist_ok=True)
    res.to_csv(out_dir / "detalle.csv", index=False)
    fac.to_csv(out_dir / "factores.csv", index=False)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
