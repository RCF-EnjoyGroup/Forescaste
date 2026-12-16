"""A/B pre-registrado: mezcla de tarifas en temporada alta (adr-high-season-mix).

Brazos: D = composición por tarifa con pesos recientes (actual); P = serie de
la propiedad en fechas de temporada alta; L = pesos de tarifa del año previo
en fechas de temporada alta. Selección por propiedad: brazo D del A/B del
2026-12-15 (outputs/ab_adr_calendar/selecciones.json). Criterios C1–C4 en
openspec/changes/adr-high-season-mix/proposal.md.

Uso: python -m scripts.ab_adr_high_season_mix [--workers 4]
"""
from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.ab_adr_calendar import WINDOWS, _context, _metrics

ARMS = {"D": None, "P": "property", "L": "ly_mix"}
KEYS = ["fin_de_ano", "semana_santa"]
SEL_PATH = Path("outputs/ab_adr_calendar/selecciones.json")


def run_cutoff(args):
    window_name, (w0, w1), cutoff = args
    from src.forecasting.adr_model import build_adr_forecast

    t0 = time.time()
    cfg, dem_adr, pick, cal, rate_mix, rev = _context()
    sel = json.loads(SEL_PATH.read_text(encoding="utf-8"))[f"{window_name}|{cutoff}"]["D"]
    c = pd.Timestamp(cutoff)
    w0, w1 = pd.Timestamp(w0), pd.Timestamp(w1)
    horizon = int((w1 - c).days)
    rm = rate_mix.loc[rate_mix["stay_date"] <= c].copy() if rate_mix is not None else None
    act = rev.loc[(rev["stay_date"] >= max(w0, c + pd.Timedelta(days=1))) & (rev["stay_date"] <= w1)]
    rows = []
    for arm, mode in ARMS.items():
        out, _ = build_adr_forecast(
            dem_adr.loc[dem_adr["stay_date"] <= c], pick, rm, c, horizon,
            dict(cfg.pickup_curve), cal, model_by_property=sel,
            high_season_keys=KEYS, high_season_mode=mode,
        )
        pred = out.set_index(["property", "stay_date"])["adr_forecast"]
        for r in act.itertuples(index=False):
            rows.append({
                "window": window_name, "cutoff": cutoff, "arm": arm,
                "property": r.property, "stay_date": r.stay_date, "model": sel.get(r.property),
                "adr_actual": r.room_revenue / r.room_nights,
                "adr_forecast": pred.get((r.property, r.stay_date), np.nan),
                "rn_actual": r.room_nights,
            })
    print(f"  {window_name} corte {cutoff}: {time.time() - t0:.0f}s", flush=True)
    return pd.DataFrame(rows)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default="outputs/ab_adr_high_season_mix")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(w, rng, c) for w, (rng, cuts) in WINDOWS.items() for c in cuts]
    with ProcessPoolExecutor(args.workers) as ex:
        detail = pd.concat(list(ex.map(run_cutoff, jobs)), ignore_index=True)
    detail = detail.loc[detail["rn_actual"] > 0]
    detail.to_csv(out / "detalle.csv", index=False)
    hol = detail.loc[detail["window"] != "control_2026"]
    ctl = detail.loc[detail["window"] == "control_2026"]
    summary = {}
    for arm in ARMS:
        h = hol.loc[hol["arm"] == arm]
        summary[arm] = {
            "feriados": _metrics(h),
            "fin_de_ano": _metrics(h.loc[h["window"] == "fin_de_ano_2025"]),
            "semana_santa": _metrics(h.loc[h["window"] == "semana_santa_2026"]),
            "control": _metrics(ctl.loc[ctl["arm"] == arm]),
            "por_propiedad_feriados": {
                p: _metrics(g) for p, g in h.groupby("property")
            },
        }
    base = summary["D"]
    for arm in ("P", "L"):
        s = summary[arm]
        c1 = s["feriados"]["wmape"] <= base["feriados"]["wmape"] * 0.85
        c2 = abs(s["feriados"]["bias"]) < abs(base["feriados"]["bias"])
        c3 = abs(s["control"]["wmape"] - base["control"]["wmape"]) < 1e-9
        worst = max(
            s["por_propiedad_feriados"][p]["wmape"] - base["por_propiedad_feriados"][p]["wmape"]
            for p in s["por_propiedad_feriados"]
        )
        c4 = worst <= 0.05
        s["criterios"] = {"C1": bool(c1), "C2": bool(c2), "C3": bool(c3), "C4": bool(c4),
                          "peor_propiedad_pp": float(worst * 100)}
    (out / "resumen.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    for arm, s in summary.items():
        print(arm, "| feriados", round(s["feriados"]["wmape"], 4), round(s["feriados"]["bias"], 4),
              "| fin_de_ano", round(s["fin_de_ano"]["wmape"], 4), round(s["fin_de_ano"]["bias"], 4),
              "| ss", round(s["semana_santa"]["wmape"], 4),
              "| control", round(s["control"]["wmape"], 4), s.get("criterios", ""))
        print("   ", {p: round(v["wmape"], 3) for p, v in s["por_propiedad_feriados"].items()})


if __name__ == "__main__":
    main()
