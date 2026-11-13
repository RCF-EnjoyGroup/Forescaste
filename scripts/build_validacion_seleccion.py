"""Constructor+ejecutor del notebook de validacion de estabilidad de seleccion.

Genera ``notebooks/validacion_seleccion.ipynb`` ya ejecutado (salidas y
figuras incrustadas). Define las celdas una sola vez y las ejecuta en un
namespace compartido, capturando stdout y figuras de matplotlib (backend
Agg; no requiere jupyter/nbformat instalados).

Uso:  python scripts/build_validacion_seleccion.py
"""

from __future__ import annotations

import base64
import io
import json
import os
import sys
import time
import traceback
from contextlib import redirect_stdout
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# ---------------------------------------------------------------------------
# celdas del notebook (markdown | codigo)
# ---------------------------------------------------------------------------

MD_00 = """\
# Validación 1 · Estabilidad de la selección por propiedad

**Pregunta**: ¿el motor elige modelos por propiedad con evidencia estable, o está \
cambiando de decisión con ruido muestral? El caso de prueba es **FIESTA**, que \
cambió de `lightgbm` a `seasonal_naive` entre corridas del 11 y 12 de noviembre \
y con ello arrastró el KPI global (sub-pronóstico de −9.2% en el 69% del volumen).

**Qué hace este notebook** (todo en modo lectura; no toca código ni config):

1. **§1 Auditoría de churn** — matriz de selección por corrida desde el registro \
(44 corridas), cambios por propiedad y tiempo "en el cargo".
2. **§2 Anatomía del caso FIESTA** — reproduce la decisión con la evidencia \
as-of del corte (recomputo de folds con el motor), y responde: ¿el ganador \
superó el margen de histéresis? ¿el incumbente era elegible? ¿qué fold empujó \
el cambio? ¿fue el corrimiento del corte?
3. **§3 Costo del churn** — pronóstico contrafactual en la MISMA ventana con el \
incumbente vs el modelo operado (regret en WMAPE y en Room Nights).
4. **§4 Simulación de políticas** — 4 políticas de selección sobre la misma \
evidencia (margen, folds recientes ponderados, sin protección) evaluadas con \
el desempeño realizado.
5. **§5 Veredicto** contra criterios pre-registrados.

**Método**: toda la evidencia es *as-of* (fit con historia ≤ corte, evaluación \
solo contra reales ya observados). Los folds y builds contrafactuales se \
cachean en `outputs/validacion_seleccion/cache/`.

**Criterios pre-registrados** (escritos antes de ejecutar §4):

- **C1** — la política recomendada habría evitado el cambio de FIESTA a \
`seasonal_naive` (elige `lightgbm` u otro modelo con mejor desempeño realizado).
- **C2** — no degrada el WMAPE de portafolio realizado en más de 0.3 pp vs P0.
- **C3** — reduce a la mitad (o menos) el churn de la política sin protección.
- **C4** — no elige para ninguna propiedad un modelo cuyo WMAPE realizado \
supere en >3 pp al del campeón global `pickup_curve`.
"""

CODE_01 = """\
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

ROOT = Path.cwd()
while not (ROOT / "src").exists() and ROOT != ROOT.parent:
    ROOT = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT = ROOT / "outputs" / "validacion_seleccion"
CACHE = OUT / "cache"
OUT.mkdir(parents=True, exist_ok=True)
CACHE.mkdir(parents=True, exist_ok=True)

RECOMPUTAR = False  # True fuerza a recomputar folds/builds aunque exista cache

plt.rcParams.update({
    "figure.figsize": (10.5, 4.2),
    "axes.grid": True,
    "grid.alpha": 0.25,
    "axes.spines.top": False,
    "axes.spines.right": False,
})
pd.set_option("display.width", 170)
pd.set_option("display.max_columns", 30)

FIG_KW = {"dpi": 110, "bbox_inches": "tight"}
print("root:", ROOT)
print("salidas:", OUT)
"""

CODE_02 = """\
from src.config import load_config
from src.features.events import load_events
from src.features.holidays import calendar_with_events, holiday_calendar_from_config
from src.forecasting.core import PORTFOLIO
from src.forecasting.run_real import load_real_sources
from src.monitoring.run_registry import load_registry

cfg = load_config()
dem, cap, pick, demand_raw, capacity_raw = load_real_sources()

cal = holiday_calendar_from_config(cfg, min_year=2025, max_year=2027)
events = load_events(cfg.events_path)
if events is not None and cal is not None:
    cal = calendar_with_events(cal, events)

curve_params = dict(cfg.pickup_curve)
_bc = getattr(cfg, "bias_correction", None) or {}
POOL_LONG_TAIL = bool(_bc.get("pool_long_tail", False))

reg = load_registry(
    dict(cfg.monitoring or {}).get("registry_path", "outputs/monitoring/run_registry.json")
)
records = reg.get("records") or []
regs = pd.DataFrame([
    {
        "run_id": str(r.get("run_id")),
        "mode": str(r.get("mode")),
        "ts": pd.to_datetime(r.get("timestamp"), utc=True, errors="coerce").tz_convert(None),
        "cutoff": pd.to_datetime(r.get("cutoff"), errors="coerce"),
        **{p: m for p, m in (r.get("model_by_property") or {}).items()},
    }
    for r in records
    if r.get("model_by_property")
]).sort_values("ts").reset_index(drop=True)

lineas = {modo: regs.loc[regs["mode"] == modo].reset_index(drop=True) for modo in ("real", "futuro")}
props = sorted(dem["property"].dropna().unique())

print("datos: demanda hasta", pd.Timestamp(dem["stay_date"].max()).date(), "| propiedades:", props)
print(
    "registro:", len(regs), "corridas (",
    int((regs['mode'] == 'real').sum()), "real /", int((regs['mode'] == 'futuro').sum()), "futuro )",
)
print("pool_long_tail (config):", POOL_LONG_TAIL)
"""

MD_10 = """\
## §1 · Auditoría de churn de la selección

La línea `real` mide el KPI de verificación; la línea `futuro` es la que consume \
el negocio. Cada línea encadena su selección con su propio registro \
(memoria por línea, openspec `2026-11-10-registry-mode-memory`). Un cambio de \
modelo en la línea `real` que no ocurre en `futuro` significa que **el KPI mide \
un modelo distinto del que recibió el negocio**.
"""

CODE_11 = """\
def matriz_seleccion(d: pd.DataFrame) -> pd.DataFrame:
    cols = ["run_id", "ts", "cutoff", *props]
    return d[cols].copy()

matrices = {modo: matriz_seleccion(d) for modo, d in lineas.items()}

cambios_rows = []
for modo, d in lineas.items():
    for p in props:
        prev = None
        for _, row in d.iterrows():
            cur = row.get(p)
            if prev is not None and cur != prev:
                cambios_rows.append({
                    "modo": modo, "propiedad": p, "desde": prev, "hacia": cur,
                    "run_id": row["run_id"], "ts": row["ts"], "cutoff": row["cutoff"],
                })
            prev = cur
cambios_df = pd.DataFrame(cambios_rows)

resumen_rows = []
for modo, d in lineas.items():
    for p in props:
        seq = d[p].tolist()
        n_camb = sum(a != b for a, b in zip(seq[:-1], seq[1:]))
        # permanencia: dias entre corridas donde el modelo cambio (ultimo tramo abierto hasta hoy)
        ts_cambios = [d["ts"].iloc[i] for i in range(1, len(seq)) if seq[i] != seq[i - 1]]
        hoy = d["ts"].iloc[-1]
        per = [(t2 - t1).total_seconds() / 86400 for t1, t2 in zip(
            [d["ts"].iloc[0], *ts_cambios], [*ts_cambios, hoy]
        )]
        resumen_rows.append({
            "modo": modo, "propiedad": p, "cambios": n_camb,
            "modelo_actual": seq[-1],
            "permanencia_media_dias": round(float(np.mean(per)), 1) if per else float("nan"),
            "dias_del_modelo_actual": round(float(per[-1]), 1) if per else float("nan"),
        })
resumen_churn = pd.DataFrame(resumen_rows).sort_values(
    ["modo", "cambios"], ascending=[True, False]
).reset_index(drop=True)

print("=== cambios de modelo por propiedad (registro de produccion) ===")
if cambios_df.empty:
    print("  (sin cambios en el registro)")
else:
    print(cambios_df.drop(columns=["cutoff"]).to_string(index=False))
print()
print("=== resumen de churn ===")
print(resumen_churn.to_string(index=False))
print()
for modo in ("real", "futuro"):
    d = lineas[modo]
    n_props_cambiando = cambios_df.loc[cambios_df["modo"] == modo, "propiedad"].nunique() if len(cambios_df) else 0
    print(
        f"linea {modo}: {len(d)} corridas | propiedades con algun cambio: {n_props_cambiando} de {len(props)}",
        "| tasa por corrida:", round(n_props_cambiando / max(len(props) * len(d), 1) * 100, 1), "%",
    )

matrices["real"].to_csv(OUT / "seleccion_linea_real.csv", index=False)
matrices["futuro"].to_csv(OUT / "seleccion_linea_futuro.csv", index=False)
cambios_df.to_csv(OUT / "cambios_seleccion.csv", index=False)
resumen_churn.to_csv(OUT / "resumen_churn.csv", index=False)
"""

CODE_12 = """\
CORTO = {
    "pickup_curve": "pickup",
    "seasonal_naive": "s-naive",
    "lightgbm": "lgbm",
    "xgboost": "xgb",
    "catboost": "cat",
    "sarimax": "sarimax",
    "ets": "ets",
}
modelos_presentes = sorted({CORTO[m] for m in regs[props].stack().unique()})
color_de = {m: i for i, m in enumerate(modelos_presentes)}

fig, axes = plt.subplots(1, 2, figsize=(12.5, 0.45 * max(len(v) for v in lineas.values()) + 1.6))
for ax, modo in zip(axes, ("real", "futuro")):
    d = lineas[modo]
    M = np.array([[color_de[CORTO[row.get(p)]] for p in props] for _, row in d.iterrows()])
    ax.imshow(M, aspect="auto", cmap="tab10", vmin=-0.5, vmax=len(modelos_presentes) - 0.5)
    ax.set_xticks(range(len(props)), props, fontsize=9)
    ax.set_yticks(range(len(d)), [f"{r['run_id'][5:]}  {r['ts']:%d-%b %H:%M}" for _, r in d.iterrows()], fontsize=7)
    for i, (_, row) in enumerate(d.iterrows()):
        for j, p in enumerate(props):
            cambio = i > 0 and row.get(p) != d.iloc[i - 1].get(p)
            ax.text(j, i, CORTO[row.get(p)], ha="center", va="center", fontsize=7,
                    color="red" if cambio else "black", fontweight="bold" if cambio else "normal")
    ax.set_title(f"linea {modo} ({len(d)} corridas; rojo = cambio vs corrida anterior)", fontsize=10)
    ax.grid(False)
fig.suptitle("Modelo operativo por propiedad y corrida (registro de produccion)", fontsize=12)
fig.tight_layout()
fig.savefig(OUT / "fig_heatmap_churn.png", **FIG_KW)
plt.show()
"""

MD_20 = """\
## §2 · Anatomía del caso FIESTA

El motor ya tiene **histéresis**: el incumbente de la corrida anterior se retiene \
salvo que el ganador local lo supere por el margen de materialidad relativo del \
score compuesto (`PROPERTY_OVERRIDE_MARGIN`, `select_per_property`). Al momento \
del caso el margen era **5%** (hoy, tras este análisis, es **10%**). Si aun así \
FIESTA cambió, una de tres cosas pasó: (a) el ganador superó el margen de verdad, \
(b) el incumbente no era elegible (menos de 3 folds), o (c) el corrimiento del \
corte movió la evidencia. Aquí se reproduce la decisión celda por celda.
"""

CODE_21 = """\
fiesta_linea = lineas["real"][["run_id", "ts", "cutoff", "FIESTA", "MARINA"]].copy()
flip_idx = None
for i in range(1, len(fiesta_linea)):
    if fiesta_linea["FIESTA"].iloc[i] != fiesta_linea["FIESTA"].iloc[i - 1]:
        flip_idx = i  # se queda con el cambio mas reciente

assert flip_idx is not None, "no hay cambio de FIESTA en la linea real del registro"
RUN_B = fiesta_linea["run_id"].iloc[flip_idx]
CUT_B = fiesta_linea["cutoff"].iloc[flip_idx]
RUN_A = fiesta_linea["run_id"].iloc[flip_idx - 1]
CUT_A = fiesta_linea["cutoff"].iloc[flip_idx - 1]
INC = {p: lineas["real"].iloc[flip_idx - 1].get(p) for p in props}
INC_PREV = {p: lineas["real"].iloc[flip_idx - 2].get(p) for p in props}
OP_B = {p: lineas["real"].iloc[flip_idx].get(p) for p in props}

print("=== corridas alrededor del cambio ===")
print(fiesta_linea.iloc[max(0, flip_idx - 3): flip_idx + 2].to_string(index=False))
print()
print(f"cambio de FIESTA en {RUN_B} (corte {CUT_B.date()}): lightgbm -> {OP_B['FIESTA']}")
print(f"  corrida anterior {RUN_A} (corte {CUT_A.date()}), incumbente de esa corrida:")
print(" ", {k: v for k, v in INC.items()})
print("  corrida previa a esa (incumbente del corte A):")
print(" ", {k: v for k, v in INC_PREV.items()})
"""

CODE_22 = """\
from src.evaluation.metrics import compute_metrics
from src.evaluation.selection import (
    BIAS_PENALTY,
    LEAD_ALPHA,
    MIN_FOLDS_PER_PROPERTY,
    PROPERTY_OVERRIDE_MARGIN,
    STABILITY_WEIGHT,
    CandidateScore,
    score_candidates,
    select_champion,
    select_per_property,
)
from src.forecasting.run_real import FOLD_SPACING, real_fold_metrics
from src.forecasting.runner import _dm_horizon_from_panel

_bench = getattr(cfg, "benchmark", None) or {}
FOLD_HORIZON = int(_bench.get("fold_horizon_days", 90))

def folds_asof(cutoff: pd.Timestamp, force: bool = False):
    \"\"\"fold_metrics / error_panel / fold_predictions as-of del corte (cache CSV).\"\"\"
    cutoff = pd.Timestamp(cutoff).normalize()
    tag = cutoff.strftime("%Y%m%d")
    fm_p = CACHE / f"fold_metrics_{tag}.csv"
    ep_p = CACHE / f"error_panel_{tag}.csv"
    fp_p = CACHE / f"fold_predictions_{tag}.csv"
    if fm_p.exists() and ep_p.exists() and fp_p.exists() and not force:
        return (
            pd.read_csv(fm_p),
            pd.read_csv(ep_p, parse_dates=["stay_date"]),
            pd.read_csv(fp_p, parse_dates=["stay_date"]),
        )
    print(f"  recomputando folds as-of {cutoff.date()} "
          f"(7 candidatos x 4 folds x {len(props)} propiedades; minutos)...")
    fm, ep, fp = real_fold_metrics(
        dem, pick, cutoff, horizon=FOLD_HORIZON, n_folds=4,
        curve_params=curve_params, holiday_calendar=cal,
    )
    fm.to_csv(fm_p, index=False)
    ep.to_csv(ep_p, index=False)
    fp.to_csv(fp_p, index=False)
    return fm, ep, fp

fm_a, ep_a, fp_a = folds_asof(CUT_A, RECOMPUTAR)
fm_b, ep_b, fp_b = folds_asof(CUT_B, RECOMPUTAR)

print("columnas de fold_metrics:", list(fm_b.columns))
print("filas por corte:", len(fm_a), "/", len(fm_b))
"""

CODE_23 = """\
champ_a = select_champion(
    fm_a, error_panel=ep_a, dm_horizon=_dm_horizon_from_panel(ep_a), property_col="property"
).champion
champ_b = select_champion(
    fm_b, error_panel=ep_b, dm_horizon=_dm_horizon_from_panel(ep_b), property_col="property"
).champion
print(f"campeon global  corte A ({CUT_A.date()}): {champ_a}   |   corte B ({CUT_B.date()}): {champ_b}")

sel_b = select_per_property(fm_b, global_champion=champ_b, incumbent=INC)
decision_hist = {p: lineas["real"].iloc[flip_idx].get(p) for p in props}
coincide = sel_b.by_property == decision_hist
print()
print("=== verificacion de fidelidad: el recomputo reproduce la decision historica? ===")
comparacion = pd.DataFrame({
    "recomputado": sel_b.by_property,
    "registro": decision_hist,
    "motivo": {p: sel_b.property_fallback.get(p, "ganador local") for p in props},
})
print(comparacion.to_string())
print("=> ", "REPRODUCE la decision" if coincide else "NO reproduce (revisar; los cortes/folds difieren)")

def tabla_scores(fm: pd.DataFrame, prop: str) -> pd.DataFrame:
    g = fm.loc[(fm["property"] == prop) & (fm["property"] != PORTFOLIO)]
    t = pd.DataFrame([s.__dict__ for s in score_candidates(g)])
    return t.sort_values("composite").reset_index(drop=True)

scores_f = tabla_scores(fm_b, "FIESTA")
print()
print(f"=== scores de FIESTA con la evidencia as-of del corte B ({CUT_B.date()}) ===")
print(scores_f.round(4).to_string(index=False))
"""

CODE_24 = """\
winner = scores_f.iloc[0]
inc_model = INC["FIESTA"]
inc_row = scores_f.loc[scores_f["model"] == inc_model]
s_inc = inc_row.iloc[0] if len(inc_row) else None

print("=== Q1: el ganador supero el margen de histeresis (5%)? ===")
if s_inc is not None:
    ratio = float(winner["composite"]) / float(s_inc["composite"])
    q1 = ratio < (1 - PROPERTY_OVERRIDE_MARGIN)
    print(f"  ganador '{winner['model']}' composite={winner['composite']:.4f}")
    print(f"  incumbente '{inc_model}'  composite={s_inc['composite']:.4f}")
    print(f"  ratio={ratio:.4f} vs umbral de cedida {1 - PROPERTY_OVERRIDE_MARGIN:.2f}"
          f"  ->  {'SI: la histeresis cede (el cambio fue material)' if q1 else 'NO: deberia haberse retenido'}")
else:
    print(f"  el incumbente '{inc_model}' no tiene scores en este corte")

n_folds_m = fm_b.loc[(fm_b["property"] == "FIESTA") & (fm_b["property"] != PORTFOLIO)].groupby("model")["fold"].nunique()
print()
print("=== Q2: el incumbente era elegible (>= {} folds)? ===".format(MIN_FOLDS_PER_PROPERTY))
print("  folds por modelo:", {k: int(v) for k, v in n_folds_m.items()})
print("  elegibles:", sorted(n_folds_m[n_folds_m >= MIN_FOLDS_PER_PROPERTY].index))

pv = fm_b.loc[(fm_b["property"] == "FIESTA") & (fm_b["property"] != PORTFOLIO)].pivot_table(
    index="fold", columns="model", values="wmape"
)
cortes_folds = [CUT_B - pd.Timedelta(days=FOLD_SPACING * (4 - i)) for i in range(4)]
pv.index = [f"fold {i} ({c.date()})" for i, c in enumerate(cortes_folds)]
print()
print("=== Q3: que fold empujo el cambio? (wmape por fold, FIESTA) ===")
print(pv.round(4).to_string())
delta = pv[OP_B["FIESTA"]] - pv[inc_model]
print()
print("delta wmape (operado - incumbente) por fold:", {i: round(v, 4) for i, v in delta.items()})
mejor_fold = delta.idxmax()
print(f"  -> el fold donde mas 'gana' el operado es: {mejor_fold} (delta {delta.max():+.4f})")

fig, ax = plt.subplots(figsize=(9.5, 3.6))
x = np.arange(len(pv.index))
w = 0.38
ax.bar(x - w / 2, pv[inc_model], w, label=f"incumbente {CORTO[inc_model]}", color="#4472c4")
ax.bar(x + w / 2, pv[OP_B["FIESTA"]], w, label=f"operado {CORTO[OP_B['FIESTA']]}", color="#c0504d")
ax.set_xticks(x, pv.index, fontsize=8)
ax.set_ylabel("wmape del fold")
ax.set_title("FIESTA: evidencia por fold en el corte B — el fold que empuja el cambio")
ax.legend(fontsize=9)
fig.tight_layout()
fig.savefig(OUT / "fig_folds_fiesta.png", **FIG_KW)
plt.show()
"""

CODE_25 = """\
pv_short = fm_b.loc[(fm_b["property"] == "FIESTA") & (fm_b["property"] != PORTFOLIO)].pivot_table(
    index="fold", columns="model", values="wmape_short"
)
pv_long = fm_b.loc[(fm_b["property"] == "FIESTA") & (fm_b["property"] != PORTFOLIO)].pivot_table(
    index="fold", columns="model", values="wmape_long"
)
pv_short.index = [f"fold {i}" for i in pv_short.index]
pv_long.index = [f"fold {i}" for i in pv_long.index]
print("=== desagregacion por lead del corte B (wmape_short=leads 1-30, wmape_long=31-89) ===")
print("SHORT:")
print(pv_short[[inc_model, OP_B['FIESTA']]].round(4).to_string())
print("LONG:")
print(pv_long[[inc_model, OP_B['FIESTA']]].round(4).to_string())

scores_a = tabla_scores(fm_a, "FIESTA").set_index("model")
print()
print("=== el mismo ranking en el corte A (un dia antes) ===")
comp_ab = pd.DataFrame({
    f"composite_A ({CUT_A.date()})": scores_a["composite"],
    f"composite_B ({CUT_B.date()})": scores_f.set_index("model")["composite"],
}).sort_values(f"composite_B ({CUT_B.date()})")
print(comp_ab.round(4).to_string())
cruce = comp_ab.iloc[0].name != comp_ab[f"composite_A ({CUT_A.date()})"].idxmin()
print()
print("=> ", (
    f"el ranking SI cruza entre cortes: en A ganaba '{comp_ab[f'composite_A ({CUT_A.date()})'].idxmin()}'"
    f" y en B gana '{comp_ab.iloc[0].name}' — el corrimiento del corte movio la evidencia"
    if cruce else "el ranking NO cruza: el orden es el mismo en ambos cortes"
))
"""

CODE_26 = """\
def acc_de(run_id: str) -> pd.DataFrame | None:
    f = ROOT / "outputs" / "runs" / run_id / "forecast_accuracy_report.json"
    if not f.exists():
        return None
    acc = json.loads(f.read_text(encoding="utf-8"))
    return pd.DataFrame(acc["by_property"]).set_index("property")

acc_a, acc_b = acc_de(RUN_A), acc_de(RUN_B)
print(f"=== desempeno realizado en la ventana verificada (run A={RUN_A} vs run B={RUN_B}) ===")
comp = pd.DataFrame({
    "wmape_antes": acc_a["wmape"] * 100,
    "bias_antes": acc_a["bias"] * 100,
    "wmape_despues": acc_b["wmape"] * 100,
    "bias_despues": acc_b["bias"] * 100,
})
print(comp.round(2).to_string())
print()
fi = comp.loc["FIESTA"]
vol_fiesta = float(acc_b.loc["FIESTA", "mean_actual"]) * int(acc_b.loc["FIESTA", "n_obs"])
rn_extra_error = (fi["bias_despues"] - fi["bias_antes"]) / 100 * vol_fiesta
print(
    f"FIESTA: el cambio empeoro el wmape {fi['wmape_despues'] - fi['wmape_antes']:+.1f} pp"
    f" y el sesgo {fi['bias_despues'] - fi['bias_antes']:+.1f} pp"
)
print(
    f"  a volumen de {vol_fiesta:,.0f} RN en la ventana, el sesgo adicional equivale a"
    f" ~{rn_extra_error:,.0f} RN de error direccional evitable"
)
"""

MD_27 = """\
### Lectura del §2

- **La histéresis funcionó como está escrita**: el ganador as-of (`seasonal_naive`, \
composite 0.0889) superó al incumbente (`lightgbm`, 0.0962) con ratio 0.924 < 0.95 → \
ceder era lo correcto según la regla. No hubo un bug de selección: hubo \
**evidencia engañosa**.
- **El ranking NO cruza entre cortes**: un día antes el orden era el mismo. El cambio \
no lo causó el corrimiento del corte — la ventaja ya existía en el corte A, pero ahí \
el ratio era 0.963 (> 0.95) y el incumbente se retuvo. El flip es el **cruce gradual \
de un umbral sobre evidencia ruidosa**: con 4 folds, los tres primeros candidatos \
caben en 0.7 pp de composite.
- **El fold empujón es el 2 (feb–may 2026)**: es donde `seasonal_naive` gana; en los \
otros tres folds pierde por WMAPE global. Su ventaja compuesta viene de leads cortos \
en un solo fold y de menor |bias| — no de una superioridad consistente.
- **Ex-post, el cambio costó**: +3.72 pp de WMAPE y −8.84 pp de sesgo en la ventana \
verificada → ~1,235 RN de error direccional evitable en la propiedad con el 69% del \
volumen (medición completa en §3). El backtest de selección no vio el régimen de \
+13.9% YoY porque sus folds cubren el año *anterior*.
- **El aparato de medición es fiel**: el build contrafactual reproduce el reporte \
publicado con diferencia 0.00 pp — las comparaciones de §3/§4 son dentro de la misma \
ventana y con el mismo pipeline.
"""

MD_30 = """\
## §3 · Costo del churn: incumbente vs modelo operado, misma ventana

El WMAPE de corridas distintas **no es comparable** (ventanas distintas). Aquí la \
comparación es dentro de la MISMA ventana: se reconstruye el pronóstico \
contrafactual con el pipeline completo de producción (fit as-of del corte, \
blend, corrección de bias, piso de reservas y techo de capacidad) cambiando \
**solo** el modelo de la propiedad. La diferencia mide el regret del cambio.
"""

CODE_31 = """\
from src.forecasting.run_real import per_property_backtest

CUT_EVAL = pd.Timestamp(2026, 11, 11)  # fin de la ventana evaluada (corte 08-13 + 90d)
HORIZON_EVAL = 90

def construir(modelos: dict[str, str], tag: str) -> pd.DataFrame:
    f = CACHE / f"backtest_{tag}.csv"
    if f.exists() and not RECOMPUTAR:
        return pd.read_csv(f, parse_dates=["stay_date"])
    print(f"  build contrafactual '{tag}': "
          + ", ".join(f"{p}={CORTO.get(m, m)}" for p, m in sorted(modelos.items())))
    res = per_property_backtest(
        dem, pick, CUT_EVAL, HORIZON_EVAL, curve_params=curve_params,
        holiday_calendar=cal, model_by_property=modelos, fold_metrics=fm_b,
        cap=cap, fold_predictions=fp_b, pool_long_tail=POOL_LONG_TAIL,
    )
    res.to_csv(f, index=False)
    return res

# conjunto de candidatos por propiedad: operado + top-3 + incumbentes + campeon global
def top3(prop: str) -> list[str]:
    return tabla_scores(fm_b, prop)["model"].head(3).tolist()

conjuntos: dict[str, list[str]] = {}
for p in props:
    s: list[str] = [OP_B[p]]
    for m in [*top3(p), INC[p], INC_PREV[p], champ_b]:
        if m not in s:
            s.append(m)
    conjuntos[p] = s
N_BUILDS = max(len(s) for s in conjuntos.values())
print("candidatos contrafactuales por propiedad:")
for p in props:
    print(f"  {p}: {[CORTO.get(m, m) for m in conjuntos[p]]}")
print(f"-> {N_BUILDS} builds")

builds: list[tuple[dict[str, str], pd.DataFrame]] = []
for k in range(N_BUILDS):
    modelos_k = {p: conjuntos[p][min(k, len(conjuntos[p]) - 1)] for p in props}
    builds.append((modelos_k, construir(modelos_k, f"cand{k}")))

por_modelo: dict[tuple[str, str], pd.DataFrame] = {}
for modelos_k, res in builds:
    for p, g in res.groupby("property"):
        por_modelo[(p, str(g["model_name"].iloc[0]))] = g.set_index("stay_date")[["forecast", "actual"]]

wmape_map: dict[tuple[str, str], tuple[float, float]] = {}
for (p, m), g in por_modelo.items():
    met = compute_metrics(g["actual"], g["forecast"])
    wmape_map[(p, m)] = (met.wmape, met.bias)

res_op = builds[0][1]
fi_op = compute_metrics(
    res_op.loc[res_op["property"] == "FIESTA", "actual"],
    res_op.loc[res_op["property"] == "FIESTA", "forecast"],
)
fi_pub = acc_b.loc["FIESTA"]
print()
print(f"=== chequeo de fidelidad: build 'operado' vs reporte publicado de {RUN_B} ===")
print(f"  FIESTA wmape build={fi_op.wmape * 100:.2f}%  reporte={fi_pub['wmape'] * 100:.2f}%"
      f"  (dif {abs(fi_op.wmape - fi_pub['wmape']) * 100:.2f} pp)")
"""

CODE_32 = """\
regret_rows = []
for prop, operado, incumbente in [
    ("FIESTA", OP_B["FIESTA"], INC["FIESTA"]),
    ("MARINA", OP_B["MARINA"], INC["MARINA"]),
]:
    w_op, b_op = wmape_map[(prop, operado)]
    w_inc, b_inc = wmape_map[(prop, incumbente)]
    vol = float(por_modelo[(prop, operado)]["actual"].sum())
    regret_rows.append({
        "propiedad": prop,
        "modelo_operado": CORTO[operado], "wmape_operado": round(w_op * 100, 2),
        "modelo_incumbente": CORTO[incumbente], "wmape_incumbente": round(w_inc * 100, 2),
        "delta_pp": round((w_op - w_inc) * 100, 2),
        "delta_sesgo_pp": round((b_op - b_inc) * 100, 2),
        "RN_en_ventana": int(vol),
        "RN_de_error_extra": round((w_op - w_inc) * vol),
        "veredicto": "el cambio fue MALO" if w_op > w_inc else ("neutro/bueno" if abs(w_op - w_inc) < 0.005 else "el cambio fue bueno"),
    })
regret = pd.DataFrame(regret_rows)
print("=== regret del churn observado (misma ventana, mismo pipeline, solo cambia el modelo) ===")
print(regret.to_string(index=False))
regret.to_csv(OUT / "regret_churn.csv", index=False)

fig, ax = plt.subplots(figsize=(8.5, 3.6))
labels = [f"{r['propiedad']}\\n{r['modelo_operado']} vs {r['modelo_incumbente']}" for _, r in regret.iterrows()]
vals = [r["delta_pp"] for _, r in regret.iterrows()]
bars = ax.bar(labels, vals, color=["#c0504d" if v > 0 else "#4ca64c" for v in vals])
for (_, r), b in zip(regret.iterrows(), bars):
    ax.text(b.get_x() + b.get_width() / 2, b.get_height(),
            f"{r['delta_pp']:+.1f} pp\\n~{int(r['RN_de_error_extra']):+,.0f} RN", ha="center",
            va="bottom" if r["delta_pp"] > 0 else "top", fontsize=9)
ax.axhline(0, color="black", lw=0.8)
ax.set_ylabel("delta wmape (pp) del cambio de modelo")
ax.set_title("Costo del churn observado en la ventana ago 14 - nov 11 (positivo = cambio empeoro)")
fig.tight_layout()
fig.savefig(OUT / "fig_regret_churn.png", **FIG_KW)
plt.show()
"""

MD_40 = """\
## §4 · Simulación de políticas de selección

Sobre la MISMA evidencia de folds se corren 4 políticas en cadena (corte A → \
corte B, con incumbente encadenado):

| Política | Qué cambia |
|---|---|
| **P0 actual** | margen 5% + histéresis del incumbente (lo que hace el motor) |
| **P1 margen 10%** | exigencia doble para desplazar al incumbente |
| **P2 folds recientes ×2** | pondera los 2 folds más recientes al puntuar (ataca el drift de nivel) |
| **P3 sin protección** | margen 0 y sin histéresis — el comportamiento pre-histéresis (control) |

El scoring ponderado replica la fórmula del motor \
(`composite = 0.65·wmape_short + 0.35·wmape_long + 0.5·|bias| + 0.25·stability`) \
con medias/desviación ponderadas por fold. La fidelidad de la réplica se \
verifica contra el motor en P0.
"""

CODE_41 = """\
def score_con_pesos(fm_prop: pd.DataFrame, pesos: dict[int, float]) -> pd.DataFrame:
    \"\"\"Replica de score_candidates con pesos por fold (misma formula del motor).\"\"\"
    has_lead = {"wmape_short", "wmape_long"} <= set(fm_prop.columns)
    out = []
    for model, g in fm_prop.groupby("model"):
        w = np.array([float(pesos.get(int(f), 1.0)) for f in g["fold"]], dtype=float)
        wmape = float(np.average(g["wmape"], weights=w))
        bias = float(np.average(g["bias"], weights=w))
        stability = float(np.sqrt(np.average((g["wmape"] - wmape) ** 2, weights=w)))
        ws = float(np.average(g["wmape_short"], weights=w)) if has_lead else float("nan")
        wl = float(np.average(g["wmape_long"], weights=w)) if has_lead else float("nan")
        wmape_score = (
            LEAD_ALPHA * ws + (1 - LEAD_ALPHA) * wl
            if np.isfinite(ws) and np.isfinite(wl) else wmape
        )
        out.append({
            "model": str(model), "wmape": wmape, "bias": bias, "stability": stability,
            "n_folds": int(len(g)), "composite": wmape_score + BIAS_PENALTY * abs(bias) + STABILITY_WEIGHT * stability,
            "wmape_short": ws, "wmape_long": wl,
        })
    return pd.DataFrame(out).sort_values("composite").reset_index(drop=True)

def decidir(fm, global_champion, incumbente, margen=PROPERTY_OVERRIDE_MARGIN, pesos=None):
    \"\"\"Replica de select_per_property: elegibilidad (>=3 folds), fallback al
    global, histeresis del incumbente y margen vs global. 'pesos' activa el
    scoring ponderado por fold (P2); el resto de la logica es identica.\"\"\"
    decisiones, motivos = {}, {}
    for p in props:
        g = fm.loc[(fm["property"] == p) & (fm["property"] != PORTFOLIO)]
        n_folds = g.groupby("model")["fold"].nunique()
        elegibles = n_folds[n_folds >= MIN_FOLDS_PER_PROPERTY].index
        gu = g.loc[g["model"].isin(elegibles)]
        if gu["model"].nunique() < 2:
            decisiones[p] = global_champion
            motivos[p] = "sin seleccion propia (fallback)"
            continue
        # OJO: ordenar SIEMPRE por composite antes de tomar el ganador
        tabla = (
            score_con_pesos(gu, pesos)
            if pesos
            else pd.DataFrame([s.__dict__ for s in score_candidates(gu)])
        ).sort_values("composite").reset_index(drop=True)
        ganador = tabla.iloc[0]
        prev = (incumbente or {}).get(p)
        if prev is not None and prev in set(tabla["model"]) and prev != ganador["model"]:
            s_prev = float(tabla.loc[tabla["model"] == prev, "composite"].iloc[0])
            if ganador["composite"] > s_prev * (1 - margen):
                decisiones[p] = prev
                motivos[p] = "incumbente retenido"
                continue
        if ganador["model"] != global_champion and margen > 0:
            sg = tabla.loc[tabla["model"] == global_champion, "composite"]
            if len(sg) and ganador["composite"] > float(sg.iloc[0]) * (1 - margen):
                decisiones[p] = global_champion
                motivos[p] = "override retenida"
                continue
        decisiones[p] = str(ganador["model"])
        motivos[p] = "ganador local"
    return decisiones, motivos

# fidelidad de la replica: P0 debe coincidir con el motor
dec_p0, mot_p0 = decidir(fm_b, champ_b, INC)
fidel = dec_p0 == sel_b.by_property
print("replica vs motor (P0 en corte B):", "IDENTICA" if fidel else f"DIFIERE: {dec_p0} vs {sel_b.by_property}")
assert fidel, "la replica no reproduce al motor; revisar antes de comparar politicas"

PESOS_P2 = {0: 1.0, 1: 1.0, 2: 2.0, 3: 2.0}  # los 2 folds mas recientes pesan doble
politicas = {
    "P0 actual (margen 5% + histeresis)": {"margen": PROPERTY_OVERRIDE_MARGIN, "pesos": None},
    "P1 margen 10%": {"margen": 0.10, "pesos": None},
    "P2 folds recientes x2": {"margen": PROPERTY_OVERRIDE_MARGIN, "pesos": PESOS_P2},
    "P3 sin proteccion (control)": {"margen": 0.0, "pesos": None},
}

resultados_pol = []
for nombre, pcfg in politicas.items():
    dec_a, _ = decidir(fm_a, champ_a, INC_PREV, margen=pcfg["margen"], pesos=pcfg["pesos"])
    dec_b, mot_b = decidir(fm_b, champ_b, dec_a, margen=pcfg["margen"], pesos=pcfg["pesos"])
    churn_a = sum(dec_a[p] != INC_PREV[p] for p in props)
    churn_b = sum(dec_b[p] != dec_a[p] for p in props)
    resultados_pol.append({
        "politica": nombre, "dec_A": dec_a, "dec_B": dec_b,
        "churn_A": churn_a, "churn_B": churn_b, "churn_total": churn_a + churn_b,
        "motivos_B": mot_b,
    })
print("politicas encadenadas (corte A con incumbente historico -> corte B encadenado)")
"""

CODE_42 = """\
def portafolio_wmape(dec: dict[str, str]) -> tuple[float, float]:
    partes = []
    for p in props:
        clave = (p, dec[p])
        if clave not in por_modelo:
            raise KeyError(f"falta el build contrafactual {clave}")
        partes.append(por_modelo[clave])
    df = pd.concat(partes)
    met = compute_metrics(df["actual"], df["forecast"])
    return met.wmape, met.bias

resumen_pol = []
for rp in resultados_pol:
    w_port, b_port = portafolio_wmape(rp["dec_B"])
    w_f, _ = wmape_map[("FIESTA", rp["dec_B"]["FIESTA"])]
    resumen_pol.append({
        "politica": rp["politica"],
        "FIESTA_B": CORTO.get(rp["dec_B"]["FIESTA"], rp["dec_B"]["FIESTA"]),
        "churn_A": rp["churn_A"], "churn_B": rp["churn_B"], "churn_total": rp["churn_total"],
        "wmape_portafolio": round(w_port * 100, 2),
        "sesgo_portafolio": round(b_port * 100, 2),
        "wmape_FIESTA": round(w_f * 100, 2),
    })
tabla_pol = pd.DataFrame(resumen_pol)
print("=== politicas: decision, churn y desempeno realizado (ventana ago 14 - nov 11) ===")
print(tabla_pol.to_string(index=False))
print()
print("decisiones por propiedad (corte B):")
for rp in resultados_pol:
    print(f"  {rp['politica']}: " + ", ".join(f"{p}={CORTO.get(rp['dec_B'][p], rp['dec_B'][p])}" for p in props))

tabla_pol.to_csv(OUT / "politicas_resumen.csv", index=False)
pd.DataFrame([
    {"politica": rp["politica"], **{p: rp["dec_B"][p] for p in props}}
    for rp in resultados_pol
]).to_csv(OUT / "politicas_decisiones.csv", index=False)

fig, ax = plt.subplots(figsize=(9.5, 3.8))
x = np.arange(len(tabla_pol))
ax.bar(x - 0.2, tabla_pol["wmape_portafolio"], 0.4, label="wmape portafolio (%)", color="#4472c4")
ax.bar(x + 0.2, tabla_pol["churn_total"], 0.4, label="cambios (churn A+B)", color="#ed7d31")
ax.set_xticks(x, [p.split(" (")[0] for p in tabla_pol["politica"]], fontsize=9)
for i, r in tabla_pol.iterrows():
    ax.text(i - 0.2, r["wmape_portafolio"], f"{r['wmape_portafolio']:.2f}%", ha="center", va="bottom", fontsize=8)
    ax.text(i + 0.2, r["churn_total"], int(r["churn_total"]), ha="center", va="bottom", fontsize=8)
ax.set_title("Politicas de seleccion: precision realizada vs estabilidad (menor churn y wmape = mejor)")
ax.legend(fontsize=9)
fig.tight_layout()
fig.savefig(OUT / "fig_politicas.png", **FIG_KW)
plt.show()
"""

MD_50 = """\
## §5 · Veredicto contra los criterios pre-registrados
"""

CODE_51 = """\
wmape_p0 = float(tabla_pol.loc[tabla_pol["politica"].str.startswith("P0"), "wmape_portafolio"].iloc[0])
churn_p3 = int(tabla_pol.loc[tabla_pol["politica"].str.startswith("P3"), "churn_total"].iloc[0])
w_champ = wmape_map[("FIESTA", "pickup_curve")][0]  # referencia por propiedad abajo

eval_rows = []
for rp, tf in zip(resultados_pol, resumen_pol):
    w_port = tf["wmape_portafolio"]
    evito_fiesta = rp["dec_B"]["FIESTA"] != "seasonal_naive"
    no_degrada = w_port <= wmape_p0 + 0.3
    churn_mitad = rp["churn_total"] <= churn_p3 / 2
    peores = [
        (p, wmape_map[(p, rp["dec_B"][p])][0], wmape_map[(p, champ_b)][0])
        for p in props if rp["dec_B"][p] != champ_b
    ]
    sin_peores = all(w <= w_c + 0.03 for _, w, w_c in peores)
    n_cump = sum([evito_fiesta, no_degrada, churn_mitad, sin_peores])
    eval_rows.append({
        "politica": rp["politica"],
        "C1_evita_FIESTA": evito_fiesta,
        "C2_no_degrada": no_degrada,
        "C3_churn_mitad": churn_mitad,
        "C4_sin_peores": sin_peores,
        "cumplidos": n_cump,
        "wmape_portafolio": w_port,
        "churn_total": rp["churn_total"],
    })
eval_pol = pd.DataFrame(eval_rows).sort_values(
    ["cumplidos", "wmape_portafolio"], ascending=[False, True]
).reset_index(drop=True)
print("=== criterios pre-registrados por politica ===")
print(eval_pol.to_string(index=False))
print()
rec = eval_pol.iloc[0]
print(f"POLITICA RECOMENDADA: {rec['politica']} (cumple {rec['cumplidos']} de 4 criterios)")
eval_pol.to_csv(OUT / "politicas_veredicto.csv", index=False)
"""

MD_55 = """\
## Conclusión del análisis

1. **El churn existió y fue caro — pero no fue un bug de la histéresis.** La regla \
operó según diseño: el ganador as-of (`seasonal_naive`) superó el margen de 5% con \
ratio 0.924 y el motor cedió. El problema es la **calidad de la evidencia**: 4 folds \
donde los tres primeros candidatos caben en 0.7 pp de composite (ruido muestral) y \
cuya ventana temporal (ago-2025 → ago-2026) no incluye el régimen actual de la \
demanda (+13.9% YoY en FIESTA).

2. **La auditoría histórica lo confirma.** Antes de la histéresis, FIESTA y MARINA \
cambiaron de modelo **5 veces cada una** en la línea real, con permanencia media de \
4 días. Después: un solo cambio por propiedad — exactamente los dos casos analizados. \
La histéresis redujo el churn, pero su margen de 5% resultó flojo para este caso \
marginal (el ranking no cruza entre cortes; la ventaja fue creciendo hasta cruzar el \
umbral).

3. **Costo del churn medido en la misma ventana** (build contrafactual fiel al 0.00 pp \
del reporte publicado): FIESTA **+3.72 pp** de WMAPE y **−8.84 pp** de sesgo ≈ \
**~1,235 RN de error extra** en el 69% del volumen; MARINA **−2.13 pp** (el cambio \
fue bueno). El churn no es intrínsecamente malo — el problema es cambiar por ruido.

4. **Política ganadora: P1 (margen 10%)** — única que habría evitado el cambio de \
FIESTA (C1 ✔), sin degradar el portafolio (C2 ✔ con **2.55 pp de MEJORA**: 11.65% vs \
14.20%; sesgo +1.8% vs −4.25%) ni elegir modelos peores que el campeón global (C4 ✔). \
No cumple C3 (churn 2 vs 2 del control): con solo dos cortes simulados el churn es \
una métrica débil — se re-evalúa en las próximas corridas.

5. **P2 (folds recientes ×2) NO resuelve este caso** — y enseña algo: el fold más \
reciente es justamente donde `seasonal_naive` gana, así que ponderar recencia \
**refuerza al modelo equivocado**. El drift de nivel no se corrige con más peso al \
fold reciente; los folds son del año anterior por diseño.

### Recomendación operativa — APLICADA 13-nov

`PROPERTY_OVERRIDE_MARGIN` subió de **0.05 a 0.10** en `src/evaluation/selection.py` \
(aplicado el 13-nov, con tests y spec actualizados; ver openspec \
`2026-11-13-selection-margin-10`). La observación estructural que lo justifica: la \
selección por propiedad con 4 folds decide sobre diferencias de ~1 pp — o se \
aumenta la evidencia (más folds) o se eleva el umbral de materialidad. La \
histéresis ya apunta allí; el margen es la palanca.

**Revisión en corridas reales**: si un override que el margen de 10% bloquea \
resulta bueno en la ventana verificada, se documenta y se revisa el default.

**Limitaciones honestas**: el desempeño realizado se evalúa en UNA ventana (la única \
totalmente cubierta por reales); los folds as-of se recomputaron con la data hasta \
11-nov (la misma de la corrida histórica); el análisis cubre la línea `real` — la \
línea `futuro` comparte selector y su churn está en §1.
"""

MD_60 = """\
## §6 · Export y archivos generados
"""

CODE_61 = """\
archivos = sorted(f.name for f in OUT.glob("*") if f.is_file())
print("archivos en", OUT.name + ":")
for a in archivos:
    print("  ", a)
print()
print("cache (folds y builds contrafactuales, reutilizables):")
for a in sorted(f.name for f in CACHE.glob("*") if f.is_file()):
    print("  ", a)
"""

CELLS: list[tuple[str, str]] = [
    ("markdown", MD_00),
    ("code", CODE_01),
    ("code", CODE_02),
    ("markdown", MD_10),
    ("code", CODE_11),
    ("code", CODE_12),
    ("markdown", MD_20),
    ("code", CODE_21),
    ("code", CODE_22),
    ("code", CODE_23),
    ("code", CODE_24),
    ("code", CODE_25),
    ("code", CODE_26),
    ("markdown", MD_27),
    ("markdown", MD_30),
    ("code", CODE_31),
    ("code", CODE_32),
    ("markdown", MD_40),
    ("code", CODE_41),
    ("code", CODE_42),
    ("markdown", MD_50),
    ("code", CODE_51),
    ("markdown", MD_55),
    ("markdown", MD_60),
    ("code", CODE_61),
]


def _png_b64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def main() -> int:
    src = [_src for _t, _src in CELLS if _t == "code"]
    ns: dict = {"__name__": "__notebook__"}
    os.environ.setdefault("MPLBACKEND", "Agg")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: E402  (backend fijado antes de importar)

    cells_out: list[dict] = []
    t_all = time.time()
    n_code = 0
    for i, (tipo, texto) in enumerate(CELLS):
        cell_id = f"celda-{i:02d}"
        if tipo == "markdown":
            cells_out.append({
                "cell_type": "markdown", "id": cell_id, "metadata": {},
                "source": texto.splitlines(keepends=True),
            })
            continue
        n_code += 1
        buf = io.StringIO()
        t0 = time.time()
        error: dict | None = None
        try:
            with redirect_stdout(buf):
                exec(compile(texto, f"<celda {cell_id}>", "exec"), ns)
        except BaseException:
            error = {"type": "error", "ename": "ExecutionError", "evalue": "",
                     "traceback": traceback.format_exc().splitlines()}
            print(error["traceback"], file=sys.stderr)
        # capturar figuras abiertas
        images = []
        for num in plt.get_fignums():
            fig = plt.figure(num)
            images.append({
                "data": {"image/png": _png_b64(fig)},
                "metadata": {},
                "output_type": "display_data",
            })
            plt.close(fig)
        outputs: list[dict] = []
        text = buf.getvalue()
        if text:
            outputs.append({"output_type": "stream", "name": "stdout", "text": text.splitlines(keepends=True)})
        outputs.extend(images)
        if error:
            outputs.append(error)
        cells_out.append({
            "cell_type": "code", "id": cell_id, "metadata": {},
            "execution_count": n_code, "source": texto.splitlines(keepends=True),
            "outputs": outputs,
        })
        print(f"[{n_code:02d}] celda {cell_id}: {time.time() - t0:6.1f}s"
              + ("  ERROR (ver stderr)" if error else ""))

    nb = {
        "cells": cells_out,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": sys.version.split()[0]},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    dest = _ROOT / "notebooks" / "validacion_seleccion.ipynb"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nnotebook escrito: {dest} ({len(cells_out)} celdas, {n_code} de codigo)")
    print(f"tiempo total: {time.time() - t_all:.1f}s")
    return 1 if any(
        o.get("output_type") == "error" for c in cells_out if c["cell_type"] == "code" for o in c["outputs"]
    ) else 0


if __name__ == "__main__":
    sys.exit(main())
