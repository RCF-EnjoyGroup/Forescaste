# -*- coding: utf-8 -*-
"""A/B de 3 brazos — calibración de la banda P10-P90 por propiedad
(knob `monitoring.interval_calibration`, openspec 2026-11-09-band-calibration).

Revisita con CORRIDAS REALES del veredicto del 2026-11-09, que fue de
replay in-sample y resultó NEGATIVO: llevar cada propiedad al 80% nominal
EMPEORABA la cobertura global (78.1% control vs 74.2-77.6%) porque dos
propiedades ya sobre-cubren 93-96% y el target por propiedad las estrecha
de más. La nota de aquel A/B dejó anotado que "el target correcto sería
global o con costo asimétrico" — este A/B prueba exactamente eso.

Brazo A (control): `enabled: false`.
Brazo B (asimétrico): `clip: [1.0, 1.50]` — solo ENSANCHA donde la
    propiedad sub-cubre (el sub-cubrimiento es el modo de fallo peligroso:
    el negocio se sorprende; el sobre-cubrimiento es conservador y seguro).
Brazo C (simétrico): `clip: [0.60, 1.50]` — el knob original, ambas
    direcciones.

Criterios pre-registrados:
1. cobertura global dentro de [78%, 85%] — no bajar del nominal-2pp;
2. propiedades fuera de ±7.5pp del 80% nominal: ESTRICTAMENTE menos que
   el control (4 de 6 en real-20261111-0842);
3. ninguna propiedad baja de 60% de cobertura (piso de seguridad: una
   banda que pierde más del 40% de los reales no sirve para planear);
4. el PUNTO no se mueve: WMAPE y bias idénticos entre brazos (la banda no
   toca `final_forecast_rn`);
5. ante empate entre B y C en 1-3, gana B por costo asimétrico.

Uso:  python -X utf8 scripts/ab_band_calibration.py <run_A> <run_B> <run_C>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

NOMINAL = 0.80
TOL = 0.075          # ±7.5pp del nominal (mismo umbral del monitoreo)
PISO_SEGURIDAD = 0.60


def _cargar(run_dir: str) -> tuple[pd.DataFrame, dict]:
    fc = pd.read_csv(Path(run_dir) / "powerbi" / "forecast.csv", encoding="utf-8")
    fc["err"] = fc["final_forecast_rn"] - fc["actual_rn"]
    acc = json.loads(
        (Path(run_dir) / "forecast_accuracy_report.json").read_text(encoding="utf-8")
    )
    cov = acc.get("interval_coverage") or {}
    por_prop = {
        str(r["property"]): float(r["coverage"])
        for r in cov.get("by_property", [])
        if r.get("coverage") is not None
    }
    global_cov = (cov.get("global") or {}).get("coverage")
    return fc, {"por_prop": por_prop, "global": global_cov, "acc": acc}


def _punto(fc: pd.DataFrame) -> dict:
    return {
        "wmape": float(fc["err"].abs().sum() / fc["actual_rn"].sum()),
        "bias": float(fc["err"].sum() / fc["actual_rn"].sum()),
    }


def main() -> int:
    if len(sys.argv) != 4:
        print(__doc__)
        return 2
    runs = {"A": sys.argv[1], "B": sys.argv[2], "C": sys.argv[3]}
    datos = {k: _cargar(v) for k, v in runs.items()}

    props = sorted({p for d in datos.values() for p in d[1]["por_prop"]})
    filas = []
    for p in props:
        fila = {"property": p}
        for brazo, (_, meta) in datos.items():
            fila[brazo] = meta["por_prop"].get(p)
        filas.append(fila)
    tabla = pd.DataFrame(filas)

    print("=" * 78)
    print("Cobertura P10-P90 por propiedad (nominal 80%, tol ±7.5pp)")
    print("=" * 78)
    with pd.option_context("display.width", 100):
        print(tabla.round(3).to_string(index=False))
    fuera = {
        brazo: int(
            sum(
                1 for p in props
                if abs(meta["por_prop"].get(p, 0.0) - NOMINAL) > TOL
            )
        )
        for brazo, (_, meta) in datos.items()
    }
    glob = {
        brazo: meta["global"] for brazo, (_, meta) in datos.items()
    }
    piso = {
        brazo: min(meta["por_prop"].values()) if meta["por_prop"] else 0.0
        for brazo, (_, meta) in datos.items()
    }
    print()
    print(f"  cobertura global:      A={glob['A']:.3f}  B={glob['B']:.3f}  C={glob['C']:.3f}")
    print(f"  fuera de ±7.5pp:       A={fuera['A']}  B={fuera['B']}  C={fuera['C']}")
    print(f"  cobertura mínima (prop): A={piso['A']:.3f}  B={piso['B']:.3f}  C={piso['C']:.3f}")

    puntos = {k: _punto(fc) for k, (fc, _) in datos.items()}
    punto_ok = (
        abs(puntos["B"]["wmape"] - puntos["A"]["wmape"]) < 1e-9
        and abs(puntos["C"]["wmape"] - puntos["A"]["wmape"]) < 1e-9
        and abs(puntos["B"]["bias"] - puntos["A"]["bias"]) < 1e-9
        and abs(puntos["C"]["bias"] - puntos["A"]["bias"]) < 1e-9
    )

    checks = {
        "1. cobertura global en [0.78, 0.85]": all(
            0.78 <= (glob[b] or 0.0) <= 0.85 for b in ("B", "C")
        ),
        "2. fuera de ±7.5pp: menos que el control": (
            fuera["B"] < fuera["A"] and fuera["C"] < fuera["A"]
        ),
        "3. piso de seguridad 60% en toda propiedad": all(
            piso[b] >= PISO_SEGURIDAD for b in ("A", "B", "C")
        ),
        "4. el punto no se mueve (WMAPE/bias idénticos)": punto_ok,
    }
    print()
    print("=" * 78)
    print("VEREDICTO contra los criterios pre-registrados")
    print("=" * 78)
    for texto, ok in checks.items():
        print(f"  [{'OK  ' if ok else 'FALLA'}] {texto}")

    # criterio 5: ante empate B vs C en 1-3, gana el asimétrico
    mejor = None
    if checks["2. fuera de ±7.5pp: menos que el control"]:
        if fuera["B"] < fuera["C"]:
            mejor = "B"
        elif fuera["C"] < fuera["B"]:
            mejor = "C"
        else:
            mejor = "B (empate en criterios 1-3 → costo asimétrico)"
    print()
    print("  DECISION:", f"activar con el brazo {mejor}" if mejor
          else "MANTENER default enabled=false (evidencia insuficiente)")
    if mejor:
        print("    brazo B: `clip: [1.0, 1.50]` (solo ensancha)")
        print("    brazo C: `clip: [0.60, 1.50]` (simétrico)")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
