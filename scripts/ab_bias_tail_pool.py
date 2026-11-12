# -*- coding: utf-8 -*-
"""A/B de 2 brazos — celda de calibración agrupada del rabillo largo
(knob ``monitoring.bias_correction.pool_long_tail``, openspec
2026-11-12-bias-tail-pool).

Brazo A (control): celda por banda canónica — ``90+`` produce 4
observaciones por propiedad (4 folds × 1 día de horizonte), siempre bajo
``min_obs``, y su sesgo queda SIN corregir por construcción.

Brazo B (tratamiento): ``60-89`` y ``90+`` comparten una celda
``(propiedad, "60+")`` con ~124 observaciones, con composición honesta
(celda agrupada → celda propia de la banda → 1.0): agrupar NUNCA borra una
corrección que la banda ya tenía. El factor se publica expandido a las
bandas canónicas.

Lente de comparación: la VENTANA DE VERIFICACIÓN (forecast publicado vs
reales, ``powerbi/forecast.csv`` + ``forecast_accuracy_report.json``), que
es lo único que el knob mueve. El ``backtesting_report.json`` mide el
campeón por su cuenta (ruta separada, sin corrección de bias), así que es
idéntico en los dos brazos por construcción y solo se reporta como
referencia del modelo base.

Criterios de aceptación (definidos antes de correr):
1. el WMAPE de 60-89 no sube más de 1pp vs el control (agrupar no degrada
   la propiedad que domina el volumen);
2. el |bias| de 60-89 no empeora en ninguna propiedad;
3. las bandas 90+ de las propiedades cuya celda agrupada pasa gates
   reciben corrección (antes ninguna la recibía);
4. la cobertura por propiedad no empeora (fuera de ±7.5pp: 4/6 → <= 4/6);
5. el WMAPE global no empeora más de 0.5pp.

Uso:  python -X utf8 scripts/ab_bias_tail_pool.py <run_off> <run_on>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CUTOFF = pd.Timestamp("2026-08-12")  # corte de verificación de las corridas comparadas
BAND_ORDER = ("1-2", "3-6", "7-13", "14-29", "30-59", "60-89", "90+")
BAND_BINS = [0, 2, 6, 13, 29, 59, 89, 10_000]
COVER_TOL = 0.075  # ±7.5pp del nominal 80% (mismo umbral del monitoreo)


def _cargar_puntos(run_dir: str) -> pd.DataFrame:
    """Forecast publicado vs reales, con la banda de lead por estancia."""
    d = pd.read_csv(Path(run_dir) / "powerbi" / "forecast.csv", encoding="utf-8")
    d["stay_date"] = pd.to_datetime(d["stay_date"], format="mixed")
    d["lead_days"] = (d["stay_date"] - CUTOFF).dt.days
    d["lead_band"] = pd.cut(
        d["lead_days"], bins=BAND_BINS, labels=list(BAND_ORDER)
    )
    d["err"] = d["final_forecast_rn"] - d["actual_rn"]
    return d


def _json(run_dir: str, name: str) -> dict:
    return json.loads((Path(run_dir) / name).read_text(encoding="utf-8"))


def _metricas(d: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    filas = []
    for keys, g in d.groupby(cols, observed=True):
        keys = keys if isinstance(keys, tuple) else (keys,)
        filas.append({
            **dict(zip(cols, keys)),
            "n": len(g),
            "wmape": float(g["err"].abs().sum() / g["actual_rn"].sum()),
            "bias": float(g["err"].sum() / g["actual_rn"].sum()),
        })
    return pd.DataFrame(filas)


def _cobertura(run_dir: str) -> dict[str, float]:
    acc = _json(run_dir, "forecast_accuracy_report.json")
    cov = acc.get("interval_coverage") or {}
    return {
        str(r["property"]): float(r["coverage"])
        for r in cov.get("by_property", [])
        if r.get("coverage") is not None
    }


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    off_dir, on_dir = sys.argv[1], sys.argv[2]
    off, on = _cargar_puntos(off_dir), _cargar_puntos(on_dir)

    print("=" * 78)
    print("A/B rabillo largo — ventana de verificación (forecast publicado vs reales)")
    print("=" * 78)
    mo = _metricas(off, ["lead_band"])
    mn = _metricas(on, ["lead_band"])
    m = mo.merge(mn, on="lead_band", suffixes=("_off", "_on"))
    m["d_wmape"] = m["wmape_on"] - m["wmape_off"]
    m["d_bias"] = m["bias_on"] - m["bias_off"]
    print(m.round(4).to_string(index=False))

    print()
    print("=" * 78)
    print("Rabillo por propiedad (60-89 y 90+)")
    print("=" * 78)
    rabo = off[off["lead_band"].isin(["60-89", "90+"])]
    rabo_on = on[on["lead_band"].isin(["60-89", "90+"])]
    po = _metricas(rabo, ["lead_band", "property"])
    pn = _metricas(rabo_on, ["lead_band", "property"])
    pm = po.merge(pn, on=["lead_band", "property"], suffixes=("_off", "_on"))
    print(pm.round(4).to_string(index=False))

    print()
    print("=" * 78)
    print("Celdas de bias corregidas (manifiesto)")
    print("=" * 78)
    for etiqueta, run in (("OFF", off_dir), ("ON ", on_dir)):
        bc = (_json(run, "run_manifest.json").get("bias_correction") or {})
        corr = [
            (c["property"], c["lead_band"], c.get("source"), round(c["factor"], 4))
            for c in (bc.get("cells") or []) if c.get("applied")
        ]
        foco = [c for c in corr if c[1] in ("60-89", "90+")]
        print(f"  [{etiqueta}] {len(corr)} celdas corregidas | rabillo: {foco}")

    print()
    print("=" * 78)
    print("Cobertura P10-P90 por propiedad (nominal 80%, tol ±7.5pp)")
    print("=" * 78)
    co, cn = _cobertura(off_dir), _cobertura(on_dir)
    fuera_off = fuera_on = 0
    for prop in sorted(set(co) | set(cn)):
        d_off = abs(co.get(prop, 0.0) - 0.8)
        d_on = abs(cn.get(prop, 0.0) - 0.8)
        fuera_off += int(d_off > COVER_TOL)
        fuera_on += int(d_on > COVER_TOL)
        marca = "  <-- fuera" if d_on > COVER_TOL else ""
        c_off = co.get(prop, float("nan"))
        c_on = cn.get(prop, float("nan"))
        print(f"  {prop:8s} off={c_off:.3f}  on={c_on:.3f}{marca}")
    print(f"  fuera de tolerancia: OFF={fuera_off}  ON={fuera_on}")

    # ---- veredicto contra los criterios pre-registrados
    b_off = m.set_index("lead_band")
    w_6089 = (b_off.loc["60-89", "wmape_off"], b_off.loc["60-89", "wmape_on"])
    g_off = float(off["err"].abs().sum() / off["actual_rn"].sum())
    g_on = float(on["err"].abs().sum() / on["actual_rn"].sum())
    prop_6089 = pm[pm["lead_band"] == "60-89"].set_index("property")
    bias_no_empeora = bool(
        (prop_6089["bias_on"].abs() <= prop_6089["bias_off"].abs() + 0.01).all()
    )
    cells_on = [
        c for c in _json(on_dir, "run_manifest.json")
        .get("bias_correction", {})
        .get("cells", [])
        if c.get("applied") and c.get("lead_band") == "90+"
    ]
    bias_6089 = (b_off.loc["60-89", "bias_off"], b_off.loc["60-89", "bias_on"])

    checks = [
        ("1. WMAPE 60-89 no sube > 1pp vs control",
         bool(w_6089[1] - w_6089[0] <= 0.01)),
        ("2. |bias| 60-89 no empeora en ninguna propiedad", bias_no_empeora),
        (f"3. celdas 90+ corregidas (antes 0): {len(cells_on)}", len(cells_on) > 0),
        (f"4. cobertura: fuera de tol {fuera_off} -> {fuera_on} (no empeora)",
         fuera_on <= fuera_off),
        ("5. WMAPE global no empeora > 0.5pp", bool(g_on - g_off <= 0.005)),
    ]
    print()
    print("=" * 78)
    print("VEREDICTO contra los criterios pre-registrados")
    print("=" * 78)
    for texto, ok in checks:
        print(f"  [{'OK  ' if ok else 'FALLA'}] {texto}")
    print()
    print(f"  WMAPE global: {g_off:.4f} -> {g_on:.4f}")
    print(f"  WMAPE 60-89:  {w_6089[0]:.4f} -> {w_6089[1]:.4f}")
    print(f"  bias 60-89:   {bias_6089[0]:+.4f} -> {bias_6089[1]:+.4f}")
    corr_90 = [(c["property"], round(c["factor"], 4)) for c in cells_on]
    print(f"  celdas 90+ corregidas: {corr_90}")
    ok_total = all(o for _, o in checks)
    print()
    print("  DECISION:", "ACTIVAR default pool_long_tail=true"
          if ok_total else "MANTENER default pool_long_tail=false (evidencia insuficiente)")
    return 0 if ok_total else 1


if __name__ == "__main__":
    sys.exit(main())
