"""A/B pre-registrado: liberación de bloqueos por segmento (segment-block-wash).

Componente aislado: forecast del segmento = on the books al corte (lo que
opera hoy para Contract) vs on the books × r(propiedad, segmento, banda),
con r aprendido as-of de los 365 días previos al corte. Criterios en
openspec/changes/segment-block-wash/proposal.md.

Uso: python -m scripts.ab_segment_block_wash
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.forecasting.segment_layer import _booked_by_segment
from src.forecasting.segments import block_wash_factors

SEGMENTS = ["Contract", "Group"]
CUTS = pd.date_range("2026-06-15", "2026-12-07", freq="7D")
LAST_ACTUAL = pd.Timestamp("2026-12-14")
H = 90
VARIANTS = {"W": (0.5, 1.0), "M": (0.5, 1.5)}


def main():
    from src.forecasting.run_real import load_real_sources

    dem, _, pick, *_ = load_real_sources()
    act = dem.groupby(["property", "stay_date", "market_segment"], as_index=False)["room_nights"].sum()
    pick = pick.loc[pick["market_segment"].isin(SEGMENTS)]
    rows = []
    for c in CUTS:
        booked = _booked_by_segment(pick, c)
        booked = booked.loc[
            (booked["stay_date"] > c)
            & (booked["stay_date"] <= min(c + pd.Timedelta(days=H), LAST_ACTUAL))
        ].copy()
        booked["lead_days"] = (booked["stay_date"] - c).dt.days
        m = booked.merge(act, on=["property", "stay_date", "market_segment"], how="left")
        m["room_nights"] = m["room_nights"].fillna(0.0)
        m["cutoff"] = c
        m["fc_base"] = m["current_booked_rn"]
        for v, clip in VARIANTS.items():
            f = block_wash_factors(pick, act, c, SEGMENTS, clip=clip)
            m[f"fc_{v}"] = m["current_booked_rn"] * [
                f.get((p, s, b), 1.0)
                for p, s, b in zip(m["property"], m["market_segment"], m["lead_days"].map(_band))
            ]
        rows.append(m)
    d = pd.concat(rows, ignore_index=True)
    out = Path("outputs/ab_segment_block_wash")
    out.mkdir(parents=True, exist_ok=True)
    d.to_csv(out / "detalle.csv", index=False)

    def met(g, col):
        a = g["room_nights"].sum()
        e = g[col] - g["room_nights"]
        return {"wmape": float(e.abs().sum() / a), "bias": float(e.sum() / a), "n": int(len(g))}

    summary = {}
    for seg in SEGMENTS:
        s = d.loc[d["market_segment"] == seg]
        summary[seg] = {}
        for col in ("fc_base", "fc_W", "fc_M"):
            summary[seg][col] = {
                "total": met(s, col),
                "por_propiedad": {p: met(g, col) for p, g in s.groupby("property")},
                "banda_0_14": met(s.loc[s["lead_days"] <= 14], col),
            }
        b = summary[seg]["fc_base"]
        for v in ("W", "M"):
            x = summary[seg][f"fc_{v}"]
            worst = max(x["por_propiedad"][p]["wmape"] - b["por_propiedad"][p]["wmape"] for p in b["por_propiedad"])
            x["criterios"] = {
                "C1": x["total"]["wmape"] <= 0.9 * b["total"]["wmape"],
                "C2": abs(x["total"]["bias"]) < abs(b["total"]["bias"]),
                "C3": worst <= 0.02,
                "C4": x["banda_0_14"]["wmape"] - b["banda_0_14"]["wmape"] <= 0.005,
                "peor_propiedad_pp": worst * 100,
            }
    (out / "resumen.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    for seg, s in summary.items():
        for col, x in s.items():
            print(seg, col, {k: round(v, 4) if isinstance(v, float) else v for k, v in x["total"].items()},
                  "0-14:", round(x["banda_0_14"]["wmape"], 4), x.get("criterios", ""))
            print("    ", {p: (round(v["wmape"], 3), round(v["bias"], 3)) for p, v in x["por_propiedad"].items()})


def _band(lead: int) -> str:
    from src.forecasting.segments import wash_band

    return wash_band(lead)


if __name__ == "__main__":
    main()
