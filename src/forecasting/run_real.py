"""Corrida end-to-end REAL sobre las tres fuentes en ``data/`` (task 10.5).

Uso::

    python -m src.forecasting.run_real              # verificación (backtest con reales)
    python -m src.forecasting.run_real --futuro     # pronóstico futuro (default: hasta 31-dic)
    python -m src.forecasting.run_real --futuro --hasta 2026-12-31

Qué hace, sin tocar código:

1. Lee ``data/capacity_daily.csv``, ``data/demand_daily.csv`` y
   ``data/pickup_by_lead.csv`` (rutas del ``config.yaml``).
2. Benchmark REAL por propiedad y portafolio: folds trimestrales (cortes a
   ``spacing·(n_folds..1)`` días del corte) × ventana del horizonte operativo
   completo (``benchmark.fold_horizon_days``, default 90), 7 candidatos. Con
   spacing = ventana, las 4 ventanas tesian el año anterior al corte —
   cada estación evaluada una vez — y NO solapan la ventana de métricas
   publicada. Se emite además un panel de errores por fecha para la prueba
   de significancia Diebold-Mariano del campeón.
3. Modo verificación (default): corte ``max_stay - horizonte`` para que el
   horizonte quede cubierto por reales observados (verificación honesta de
   las métricas).
4. Modo ``--futuro``: corte = último real y horizonte hasta ``--hasta``.
   La ventana futura NO tiene reales, así que métricas y desgloses provienen
   de un backtest real sobre la ventana ANTERIOR al corte. Ese backtest
   repite la selección del campeón **as-of** al inicio de la ventana y el
   campeón resultante la opera con el pipeline de producción (fit/predict/
   blend + piso de reservas + techo de capacidad): las métricas miden el
   pipeline completo sin ventaja retrospectiva
   (``metrics_source: injected_backtest`` + ``eval_model_by_property`` en
   el manifiesto); jamás se inventan reales futuros.
5. El CAMPEÓN del benchmark opera el forecast: el runner lo despacha por
   propiedad (selección por propiedad cuando hay evidencia suficiente) y
   ejecuta el backtest T-90..T-1 muestreado que alimenta los residuos por
   banda de lead de P10/P50/P90 y el entregable ``backtesting_report.json``.
6. Verifica los criterios de aceptación y sale con código ≠ 0 si alguno falla.

Salida: ``outputs/runs/real-<fecha>/`` o ``outputs/runs/futuro-<fecha>/``
con los 10 entregables + manifiesto.
"""

from __future__ import annotations

from dataclasses import replace

import argparse
import json
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pandas as pd

from src.config import load_config
from src.data.schema import SourceKind, detect_schema
from src.evaluation.metrics import compute_metrics
from src.evaluation.selection import select_per_property
from src.forecasting.constraints import apply_capacity_constraint
from src.forecasting.core import (
    CANDIDATE_MODELS,
    PORTFOLIO,
    _apply_aliases,
    _normalize_capacity,
    _normalize_demand,
    _normalize_pickup,
    apply_bias_factors,
    build_forecasts,
    fit_candidate,
    lead_bias_factors,
    predict_candidate,
)
from src.forecasting.runner import _dm_horizon_from_panel, run_end_to_end
from src.forecasting.segments import eligible_segments
from src.features.events import load_events
from src.features.holidays import (
    HolidayCalendar,
    calendar_with_events,
    holiday_calendar_from_config,
)
from src.monitoring.run_registry import latest_record, load_registry
from src.reporting.benchmark import run_benchmark

# Ventana de cada fold = horizonte OPERATIVO completo (config
# ``benchmark.fold_horizon_days``). Con spacing trimestral y 4 folds, las 4
# ventanas tesian el año anterior al corte: cada estación evaluada una vez.
# (Antes 30d: la selección era ciega al régimen largo leads 30–90.)
FOLD_HORIZON = 90  # ventana de cada fold (días)
FOLD_SPACING = 90  # separación trimestral entre folds
LEAD_SPLIT = 30  # leads 1-30 = operativo, 31+ = planeación (composite ponderado)
ML_MIN_TRAIN_OBS = 60


# --------------------------------------------------------------------------
# carga de las tres fuentes reales (crudas; el runner aplica alias/esquema)
# --------------------------------------------------------------------------

def _incumbente_previo(cfg: Any, mode: str = "futuro") -> dict[str, Any] | None:
    """Estado previo del registro para la memoria entre corridas.

    Helper único de lectura (openspec 2026-11-10-registry-mode-memory y
    2026-11-10-fix-futuro-registry-access): ``monitoring`` es un MAPA en
    ``src.config`` — la ruta se lee con ``.get``, jamás por atributo
    (acceso por atributo revienta con ``AttributeError``). Filtra por
    modo: la línea futura encadena a futuros. Sin ruta o sin registro
    → ``None`` (memoria vacía, jamás excepción).
    """
    path = (getattr(cfg, "monitoring", None) or {}).get("registry_path")
    if not path:
        return None
    registro = load_registry(path)
    return latest_record(registro, mode=mode)


def load_real_sources() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Lee los CSVs reales y devuelve (demand, capacity, pickup, demand_aliased, capacity_aliased).

    Las propiedades cerradas (``data.excluded_properties``) se filtran tras
    resolver alias: no cruzan al benchmark ni a la corrida end-to-end.
    """
    cfg = load_config()
    paths = cfg.source_paths
    demand = pd.read_csv(paths["demand"])
    capacity = pd.read_csv(paths["capacity"])
    pickup = pd.read_csv(paths["pickup"])

    dem_schema = detect_schema(demand, SourceKind.DEMAND, cfg.column_hints)
    cap_schema = detect_schema(capacity, SourceKind.CAPACITY, cfg.column_hints)
    pk_schema = detect_schema(pickup, SourceKind.PICKUP, cfg.column_hints)

    demand = _apply_aliases(demand, dem_schema, cfg.property_aliases)
    capacity = _apply_aliases(capacity, cap_schema, cfg.property_aliases)
    pickup = _apply_aliases(pickup, pk_schema, cfg.property_aliases)

    excluded = [str(p) for p in cfg.excluded_properties]
    if excluded:
        demand = demand.loc[~demand[dem_schema.property_col].astype(str).isin(excluded)]
        capacity = capacity.loc[~capacity[cap_schema.property_col].astype(str).isin(excluded)]
        pickup = pickup.loc[~pickup[pk_schema.property_col].astype(str).isin(excluded)]
        print(f"      propiedades cerradas excluidas: {excluded}")

    dem = _normalize_demand(demand, dem_schema)
    cap = _normalize_capacity(capacity, cap_schema)
    pick = _normalize_pickup(pickup, pk_schema)
    return dem, cap, pick, demand, capacity


# --------------------------------------------------------------------------
# benchmark real: folds trimestrales × propiedades + portafolio bottom-up
# --------------------------------------------------------------------------


def fold_cutoffs_for(
    cutoff: pd.Timestamp, n_folds: int = 4, spacing: int = FOLD_SPACING
) -> list[pd.Timestamp]:
    """Cortes de los folds de selección: spacing días entre ventanas.

    Con ``spacing == horizon`` las ventanas ``[c+1, c+horizon]`` son
    contiguas y tesian exactamente los ``spacing·n_folds`` días previos al
    corte; el último fold termina en ``cutoff`` y por lo tanto NO solapa la
    ventana de reporte ``(cutoff, cutoff+horizonte]``.
    """
    return [
        pd.Timestamp(cutoff) - pd.Timedelta(days=spacing * (n_folds - i))
        for i in range(n_folds)
    ]


def _wmape_or_nan(actual, pred) -> float:
    """WMAPE del tramo, NaN si el tramo no tiene observaciones válidas.

    Un segmento con pocas fechas deja vacío el tramo largo al partir por
    lead: eso es evidencia insuficiente, no un error de la corrida.
    """
    if len(actual) == 0 or len(pred) == 0:
        return float("nan")
    try:
        return float(compute_metrics(actual, pred).wmape)
    except ValueError:
        return float("nan")


def _fold_window(
    dem_p: pd.DataFrame, c: pd.Timestamp, dates: pd.DatetimeIndex,
) -> pd.Series | None:
    """Reales de la ventana del fold; ``None`` si la propiedad no es evaluable."""
    # grilla diaria COMPLETA de la propiedad: el train se recorta as-of
    # en el fit (fit_candidate filtra ≤ corte); los reales de la
    # ventana del fold viven DESPUÉS del corte del fold
    full = dem_p.groupby("stay_date")["room_nights"].sum().sort_index()
    if full.empty:
        return None
    grid = pd.date_range(full.index.min(), full.index.max(), freq="D")
    vals = full.reindex(grid).to_numpy(dtype=float)
    series_daily = pd.Series(vals, index=grid)
    actual_win = series_daily.reindex(dates).dropna()
    train_obs = series_daily.loc[series_daily.index <= c].dropna()
    if len(train_obs) < ML_MIN_TRAIN_OBS or actual_win.empty:
        return None
    return actual_win


def _fold_model_task(
    model: str, c: pd.Timestamp, dates: pd.DatetimeIndex,
    dem_p: pd.DataFrame, pick_p: pd.DataFrame,
    horizon: int, curve_params: dict | None, holiday_calendar,
) -> pd.Series:
    """Un (fold, propiedad, candidato) del benchmark: fit + predict.

    Unidad independiente (solo lee sus datos): ``real_fold_metrics`` la puede
    correr en procesos y ensamblar en el orden serial, con resultados
    idénticos a la ejecución en serie (openspec parallel-benchmark).
    """
    fitted = fit_candidate(
        model, dem_p, pick_p, c, horizon, curve_params, holiday_calendar
    )
    pred = predict_candidate(fitted, pick_p, dates)
    return pred.set_index("stay_date")["raw_forecast_rn"]


def _run_tasks(tasks: list[tuple], n_jobs: int) -> list[pd.Series]:
    """Corre las tareas en serie o en procesos; devuelve en el orden recibido."""
    if n_jobs == 1 or len(tasks) <= 1:
        return [_fold_model_task(*t) for t in tasks]
    from joblib import Parallel, delayed

    return Parallel(n_jobs=n_jobs, backend="loky")(
        delayed(_fold_model_task)(*t) for t in tasks
    )


def real_fold_metrics(
    dem: pd.DataFrame, pick: pd.DataFrame, cutoff: pd.Timestamp,
    horizon: int = FOLD_HORIZON, n_folds: int = 4,
    curve_params: dict | None = None,
    holiday_calendar=None,
    models: list[str] | None = None,
    n_jobs: int = 1,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Métricas out-of-sample REALES de los 7 candidatos, por propiedad.

    ``models`` restringe/extiende la lista de candidatos (default: los 7 de
    RN). El benchmark de ADR la usa para evaluar solo ``adr.candidates``,
    incluidos los candidatos exclusivos de ADR (``ADR_CANDIDATE_MODELS``).

    Cada fold entrena con la historia ≤ corte del fold y evalúa los
    ``horizon`` días siguientes contra reales, usando el MISMO pipeline
    fit/predict de producción (``core.fit_candidate``/``predict_candidate``).
    Folds trimestrales: cortes a ``spacing·(n_folds..1)`` días del corte →
    cubren estaciones distintas y no solapan la ventana de reporte
    ``(cutoff, cutoff+horizonte]``.

    Returns
    -------
    (fold_metrics, error_panel, fold_predictions):
        ``fold_metrics``: model/fold/property/mape/wmape/mae/rmse/bias (una
        fila por candidato × propiedad × fold; ``PORTFOLIO`` = suma
        bottom-up de las propiedades evaluadas en el fold).
        ``error_panel``: errores por fecha al grano portafolio (base de la
        prueba Diebold-Mariano campeón vs subcampeón).
        ``fold_predictions``: predicciones por (property, fold, model) con
        su real y su lead — datos que el loop ya computa y que alimentan
        los residuos del forecast operativo para los intervalos (spec
        forecasting: banda por propiedad con residuos de lo que opera).
    """
    props = sorted(dem["property"].dropna().unique())
    fold_cutoffs = fold_cutoffs_for(cutoff, n_folds)
    model_list = list(models) if models else list(CANDIDATE_MODELS)

    rows: list[dict] = []
    errors: list[dict] = []
    pred_rows: list[dict] = []
    # ``n_jobs``: las tareas (fold, propiedad, candidato) son independientes;
    # se ensamblan en el orden serial, así que el resultado no depende de n_jobs
    dem_by_prop = {p: dem.loc[dem["property"] == p] for p in props}
    pick_by_prop = {p: pick.loc[pick["property"] == p] for p in props}
    fold_dates = [
        pd.date_range(c + pd.Timedelta(days=1), periods=horizon, freq="D")
        for c in fold_cutoffs
    ]
    windows: dict[tuple[int, str], pd.Series] = {}
    for fi, c in enumerate(fold_cutoffs):
        for p in props:
            win = _fold_window(dem_by_prop[p], c, fold_dates[fi])
            if win is not None:
                windows[(fi, p)] = win
    keys = [
        (fi, p, model)
        for fi in range(len(fold_cutoffs)) for p in props if (fi, p) in windows
        for model in model_list
    ]
    tasks = [
        (
            model, fold_cutoffs[fi], fold_dates[fi], dem_by_prop[p],
            pick_by_prop[p], horizon, curve_params, holiday_calendar,
        )
        for fi, p, model in keys
    ]
    results = dict(zip(keys, _run_tasks(tasks, int(n_jobs))))
    for fi, c in enumerate(fold_cutoffs):
        per_prop: dict[str, dict[str, pd.Series]] = {}
        actual_by_prop: dict[str, pd.Series] = {}
        for p in props:
            if (fi, p) not in windows:
                continue
            actual_win = windows[(fi, p)]
            preds: dict[str, pd.Series] = {}
            for model in model_list:
                preds[model] = results[(fi, p, model)]
                for d, v in preds[model].items():
                    pred_rows.append(
                        {
                            "property": p, "fold": fi, "model": model,
                            "stay_date": d, "lead_days": int((d - c).days),
                            "forecast": float(v),
                            "actual": float(actual_win.get(d, float("nan"))),
                        }
                    )
            per_prop[p] = preds
            actual_by_prop[p] = actual_win

        if not per_prop:
            continue
        # fechas donde TODAS las propiedades evaluadas tienen actual → portafolio honesto
        common = None
        for p in per_prop:
            idx = actual_by_prop[p].index
            common = idx if common is None else common.intersection(idx)
        evaluated = sorted(per_prop)

        for model in model_list:
            for p in evaluated:
                act = actual_by_prop[p].to_numpy()
                pred = per_prop[p][model].reindex(actual_by_prop[p].index).to_numpy()
                met = compute_metrics(act, pred)
                # desagregación por lead: wmape operativo (1-30) vs planeación (31-89)
                # desagregación por lead: wmape operativo (1-30) vs planeación
                rows.append({
                    "model": model, "fold": fi, "property": p,
                    **met.to_dict(),
                    "wmape_short": _wmape_or_nan(act[:LEAD_SPLIT], pred[:LEAD_SPLIT]),
                    "wmape_long": _wmape_or_nan(act[LEAD_SPLIT:], pred[LEAD_SPLIT:]),
                })
            if common is not None and len(common) > 0:
                port_pred = pd.concat(
                    [per_prop[p][model].reindex(common) for p in evaluated], axis=1
                ).sum(axis=1)
                port_actual = pd.concat(
                    [actual_by_prop[p].reindex(common) for p in evaluated], axis=1
                ).sum(axis=1)
                pa, pp = port_actual.to_numpy(), port_pred.to_numpy()
                met = compute_metrics(pa, pp)
                rows.append({
                    "model": model, "fold": fi, "property": PORTFOLIO,
                    **met.to_dict(),
                    "wmape_short": _wmape_or_nan(pa[:LEAD_SPLIT], pp[:LEAD_SPLIT]),
                    "wmape_long": _wmape_or_nan(pa[LEAD_SPLIT:], pp[LEAD_SPLIT:]),
                })
                for d, a, f in zip(common, pa, pp):
                    errors.append(
                        {"model": model, "fold": fi, "stay_date": d, "actual": a, "forecast": f}
                    )
    fold_predictions = (
        pd.DataFrame(
            pred_rows,
            columns=["property", "fold", "model", "stay_date", "lead_days", "forecast", "actual"],
        )
        if pred_rows
        else pd.DataFrame(
            columns=["property", "fold", "model", "stay_date", "lead_days", "forecast", "actual"]
        )
    )
    return pd.DataFrame(rows), pd.DataFrame(errors), fold_predictions


# --------------------------------------------------------------------------
# backtest por propiedad (mismo pipeline del runner): eval de corrida futura
# --------------------------------------------------------------------------

def per_property_backtest(
    dem: pd.DataFrame,
    pick: pd.DataFrame,
    cutoff: pd.Timestamp,
    horizon: int = 30,
    curve_params: dict | None = None,
    holiday_calendar=None,
    model_by_property: dict[str, str] | None = None,
    fold_metrics: pd.DataFrame | None = None,
    *,
    cap: pd.DataFrame | None = None,
    fold_predictions: pd.DataFrame | None = None,
    pool_long_tail: bool = False,
) -> pd.DataFrame:
    """Backtest por propiedad con el MISMO pipeline del runner (campeón opera).

    Corresponde a ``build_forecasts`` (fit/predict/blend de producción) con
    corte ``cutoff - horizon``, de modo que la ventana evaluada está
    completamente cubierta por reales observados. ``model_by_property`` es la
    selección AS-OF ese mismo corte — la evaluación mide el pipeline completo
    (selección + forecast) sin ventaja retrospectiva; sin ella opera
    ``pickup_curve`` (default legado documentado). Con ``cap`` se aplican
    piso de reservas y techo de capacidad (``apply_capacity_constraint``):
    la métrica mide el forecast PUBLICADO, no una versión intermedia.

    Con ``fold_predictions`` (de la selección as-of de ESA ventana) se
    incluye también la corrección de bias por (propiedad, banda) del
    pipeline publicado: la evaluación mide literalmente lo que se
    publicaría, punto corregido incluido.

    Devuelve ``property, stay_date, lead_days, forecast, actual`` (+ el
    ``model_name`` que operó cada fila): en la corrida futura es la base de
    las métricas y desgloses (no hay reales en el horizonte futuro; nunca
    se inventan).
    """
    c = pd.Timestamp(cutoff) - pd.Timedelta(days=int(horizon))
    props = sorted(dem["property"].dropna().unique())
    models = {p: "pickup_curve" for p in props}
    models.update({str(p): str(m) for p, m in (model_by_property or {}).items()})

    raw, _, blend_bt = build_forecasts(
        models, dem, pick, c, int(horizon), curve_params, holiday_calendar,
        fold_metrics=fold_metrics,
    )
    if fold_predictions is not None and len(fold_predictions) > 0:
        # corrección de bias aprendida de los folds AS-OF de esta ventana
        # (misma evidencia que habría visto la corrida operada entonces);
        # `pool_long_tail` viene de la config para que la evaluación mida
        # literalmente lo que publicaría el runner con el knob activo
        factors_bt, _ = lead_bias_factors(
            fold_predictions, models, blend_bt, dem,
            pool_long_tail=pool_long_tail,
        )
        raw = apply_bias_factors(raw, factors_bt)

    if cap is not None and not cap.empty:
        cap_daily = (
            cap.dropna(subset=["capacity"])
            .groupby(["property", "stay_date"], as_index=False)["capacity"]
            .max()
        )
        raw = raw.merge(cap_daily, on=["property", "stay_date"], how="left")
        # mediana as-of del corte del backtest (nunca futuro)
        prop_cap = cap.loc[cap["stay_date"] <= c].groupby("property")["capacity"].median()
        raw["capacity"] = raw["capacity"].fillna(raw["property"].map(prop_cap)).fillna(100.0)
        constrained, _ = apply_capacity_constraint(raw)
        raw["forecast"] = constrained["final_forecast_rn"]
    else:
        raw["forecast"] = raw["raw_forecast_rn"]

    # con desglose por segmento hay varias filas por propiedad/fecha: el
    # real de la evaluación es el TOTAL de la propiedad, nunca el RN de un
    # segmento (sin esto cada fecha se duplica y el WMAPE se dispara)
    actual = (
        dem.groupby(["property", "stay_date"], as_index=False)["room_nights"]
        .sum()
        .rename(columns={"room_nights": "actual"})
    )
    merged = raw.merge(actual, on=["property", "stay_date"], how="inner")
    if merged.empty:
        return pd.DataFrame(
            columns=["property", "stay_date", "lead_days", "forecast", "actual"]
        )
    out = merged
    out["lead_days"] = (
        pd.to_numeric(out["lead_days"], errors="coerce").fillna(horizon).astype(int)
    )
    cols = ["property", "stay_date", "lead_days", "forecast", "actual"]
    if "model_name" in out.columns:
        cols.append("model_name")
    return out[cols].reset_index(drop=True)


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------


def _segment_fold_frames(
    dem: pd.DataFrame, pick: pd.DataFrame, cfg
) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """Frames con clave compuesta por segmento para el benchmark propio.

    Solo entran los segmentos que superan la guarda de volumen; el resto
    opera por mix (fallback declarado en el runner).
    """
    seg_col = "market_segment"
    if seg_col not in dem.columns or seg_col not in pick.columns:
        return None, None
    min_obs = int((cfg.segments or {}).get("min_obs", 30))
    min_rn = int((cfg.segments or {}).get("min_rn", 100))
    pairs: list[dict] = []
    for prop, g in dem.groupby("property", sort=True):
        for seg in eligible_segments(g, seg_col, "room_nights", min_obs=min_obs, min_rn=min_rn):
            pairs.append({"property": prop, seg_col: seg})
    if not pairs:
        return None, None
    pairs_df = pd.DataFrame(pairs)
    dem_seg = dem.merge(pairs_df, on=["property", seg_col], how="inner").copy()
    dem_seg["property"] = (
        dem_seg["property"].astype(str) + " || " + dem_seg[seg_col].astype(str)
    )
    pick_seg = pick.merge(pairs_df, on=["property", seg_col], how="inner").copy()
    pick_seg["property"] = (
        pick_seg["property"].astype(str) + " || " + pick_seg[seg_col].astype(str)
    )
    common = set(dem_seg["property"]) & set(pick_seg["property"])
    return (
        dem_seg.loc[dem_seg["property"].isin(common)],
        pick_seg.loc[pick_seg["property"].isin(common)],
    )
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m src.forecasting.run_real",
        description="Corrida real end-to-end sobre data/*.csv",
    )
    parser.add_argument(
        "--futuro", "--future", action="store_true",
        help=("pronostica desde el último real hasta --hasta (default: fin de año); "
              "métricas y banda provienen de un backtest real previo, porque la "
              "ventana futura aún no tiene reales"),
    )
    parser.add_argument(
        "--hasta", "--until", default=None, metavar="YYYY-MM-DD",
        help="fecha final inclusive del horizonte futuro (default: 31-dic del último año con reales)",
    )
    parser.add_argument(
        "--segments", action="store_true",
        help="habilita el forecast por segmento en esta corrida",
    )
    parser.add_argument(
        "--shadow", action="store_true",
        help="modo sombra: segmentos calculados y reportados, NO publicados",
    )
    parser.add_argument(
        "--revenue", action="store_true",
        help="habilita Room Revenue como segundo target en esta corrida",
    )
    args = parser.parse_args(argv)

    t0 = time.time()
    cfg = load_config()
    if args.segments or args.shadow or args.revenue:
        cfg = replace(
            cfg,
            segments={
                **cfg.segments,
                "enabled": bool(
                    args.segments or args.shadow or cfg.segments.get("enabled")
                ),
                "publish": (
                    False if args.shadow else cfg.segments.get("publish", True)
                ),
            },
            revenue={
                **cfg.revenue,
                "enabled": bool(args.revenue or cfg.revenue.get("enabled")),
            },
            adr={
                **cfg.adr,
                "enabled": bool(args.revenue or cfg.adr.get("enabled")),
            },
        )
    print("[1/5] Leyendo fuentes reales...")
    dem, cap, pick, demand_raw, capacity_raw = load_real_sources()
    max_stay = pd.Timestamp(dem["stay_date"].max())

    if args.futuro:
        hasta = (
            pd.Timestamp(args.hasta) if args.hasta
            else pd.Timestamp(max_stay.year, 12, 31)
        )
        horizon = int((hasta - max_stay).days)
        if horizon <= 0:
            print(
                f"ERROR: el último real ({max_stay.date()}) ya alcanza {hasta.date()}; "
                "use --hasta con una fecha posterior al último real.",
                file=sys.stderr,
            )
            return 2
        cutoff = max_stay
        cfg = replace(cfg, forecast_horizon=horizon)
        modo = f"FUTURO {cutoff.date() + pd.Timedelta(days=1)} -> {hasta.date()}"
        run_kind = "futuro"
    else:
        horizon = int(cfg.forecast_horizon)
        cutoff = max_stay - pd.Timedelta(days=horizon)
        modo = f"VERIFICACIÓN (corte {horizon}d antes del último real)"
        run_kind = "real"

    print(
        f"      demand={len(dem):,} filas | capacity={len(cap):,} | "
        f"pickup={len(pick):,} | corte={cutoff.date()} | horizonte={horizon}d"
    )
    print(f"      modo: {modo}")

    # ventanas de fold del benchmark (config ``benchmark``; sin tocar código)
    bench_cfg = dict(cfg.benchmark or {})
    fold_horizon = int(bench_cfg.get("fold_horizon_days", FOLD_HORIZON))
    n_folds = int(bench_cfg.get("n_folds", 4))
    # procesos del benchmark (openspec parallel-benchmark); no cambia resultados
    n_jobs = int(bench_cfg.get("n_jobs", 1))
    print(
        f"      folds de selección: {n_folds} × {fold_horizon}d "
        f"(tesing {n_folds * FOLD_SPACING}d previos al corte)"
    )

    print(f"[2/5] Benchmark real (folds trimestrales × {fold_horizon}d, 7 candidatos, por propiedad)...")
    curve_params = dict(cfg.pickup_curve)
    holiday_cal = holiday_calendar_from_config(
        cfg,
        min_year=int(pd.Timestamp(dem["stay_date"].min()).year),
        max_year=int(pd.Timestamp(dem["stay_date"].max()).year) + 1,
    )
    events_df = load_events(cfg.events_path)
    if events_df is not None:
        base_cal = holiday_cal if holiday_cal is not None else HolidayCalendar(
            dates=pd.DatetimeIndex([]), windows=pd.Series(dtype=object),
            countries=(), window_days=int(dict(cfg.holidays).get("window_days", 4)),
        )
        holiday_cal = calendar_with_events(base_cal, events_df)
    if holiday_cal is not None:
        desc = holiday_cal.describe()
        print(f"      feriados/eventos: {desc['n_dates']} fechas "
              f"({desc['n_holiday_dates']} feriados) {desc['countries']} "
              f"(ventana ±{holiday_cal.window_days}d)")
    if events_df is not None:
        print(f"      eventos privados: {len(events_df)} cargados de '{cfg.events_path}'")
    folds, error_panel, fold_predictions = real_fold_metrics(
        dem, pick, cutoff, horizon=fold_horizon, n_folds=n_folds,
        curve_params=curve_params, holiday_calendar=holiday_cal,
        n_jobs=n_jobs,
    )
    if folds.empty:
        print("ERROR: el benchmark no produjo evaluaciones (¿histórico insuficiente?).", file=sys.stderr)
        return 1
    port = folds.loc[folds["property"] == PORTFOLIO]
    print(f"      {len(folds)} evaluaciones. Media por modelo (portafolio):")
    print(
        port.groupby("model")[["mape", "wmape"]]
        .mean().sort_values("wmape").round(3).to_string()
    )

    # benchmarks propios de segmento y revenue (opt-in): solo con los knobs
    # encendidos — cada uno es una pasada completa de folds sobre su serie.
    segment_folds: pd.DataFrame | None = None
    revenue_folds: pd.DataFrame | None = None
    adr_folds: pd.DataFrame | None = None
    adr_preds: pd.DataFrame | None = None
    if (cfg.segments or {}).get("enabled"):
        dem_seg, pick_seg = _segment_fold_frames(dem, pick, cfg)
        if dem_seg is not None and pick_seg is not None:
            print("[3b/5] Benchmark por segmento (solo segmentos elegibles)...")
            segment_folds, _, _ = real_fold_metrics(
                dem_seg, pick_seg, cutoff, horizon=fold_horizon, n_folds=n_folds,
                curve_params=curve_params, holiday_calendar=holiday_cal,
                n_jobs=n_jobs,
            )
            print(f"      {len(segment_folds)} evaluaciones de segmento")
        else:
            print("      sin segmentos elegibles: solo reparto por mix")
    if (cfg.revenue or {}).get("enabled") and "room_revenue" in dem.columns:
        print("[3c/5] Benchmark de Room Revenue...")
        rev_daily = (
            dem.dropna(subset=["room_revenue"])
            .groupby(["property", "stay_date"], as_index=False)[
                ["room_revenue", "room_nights"]
            ]
            .sum()
        )
        rev_daily = rev_daily.loc[rev_daily["room_nights"] > 0].copy()
        # target de ADR = revenue/RN de cada fecha, no revenue diario
        dem_rev = pd.DataFrame(
            {
                "property": rev_daily["property"],
                "stay_date": rev_daily["stay_date"],
                "room_nights": (
                    rev_daily["room_revenue"] / rev_daily["room_nights"]
                ),
            }
        )
        revenue_folds, _, _ = real_fold_metrics(
            dem_rev, pick, cutoff, horizon=fold_horizon, n_folds=n_folds,
            curve_params=curve_params, holiday_calendar=holiday_cal,
            n_jobs=n_jobs,
        )
        print(f"      {len(revenue_folds)} evaluaciones de revenue")
        if (cfg.adr or {}).get("enabled"):
            print("[3d/5] Benchmark de ADR...")
            adr_folds, _, adr_preds = real_fold_metrics(
                dem_rev, pick, cutoff, horizon=fold_horizon, n_folds=n_folds,
                curve_params=curve_params, holiday_calendar=holiday_cal,
                n_jobs=n_jobs,
                models=list((cfg.adr or {}).get("candidates") or []) or None,
            )
            print(f"      {len(adr_folds)} evaluaciones de ADR")
    eval_frame: pd.DataFrame | None = None
    eval_models: dict[str, str] | None = None
    if args.futuro:
        # La evaluación mide el PIPELINE completo (selección + forecast), no
        # solo el forecast: el benchmark se repite con corte al INICIO de la
        # ventana de backtest (as-of, sin ventaja retrospectiva) y el campeón
        # resultante opera esa ventana — así `metrics_source: injected_backtest`
        # es literalmente cierto: son las métricas que el motor publicaría si
        # hubiera corrido hace `horizon` días.
        cutoff_eval = cutoff - pd.Timedelta(days=horizon)
        print(
            f"[3/5] Backtest real T-{horizon}d — selección as-of {cutoff_eval.date()}, "
            "el campeón opera la evaluación..."
        )
        folds_eval, error_panel_eval, preds_eval = real_fold_metrics(
            dem, pick, cutoff_eval, horizon=fold_horizon, n_folds=n_folds,
            curve_params=curve_params, holiday_calendar=holiday_cal,
            n_jobs=n_jobs,
        )
        if folds_eval.empty:
            print("ERROR: folds de evaluación sin datos (histórico insuficiente).", file=sys.stderr)
            return 1
        bench_eval = run_benchmark(
            folds_eval, error_panel=error_panel_eval, source="real_backtest",
            dm_horizon=_dm_horizon_from_panel(error_panel_eval),
        )
        # histéresis: mismo trato que la corrida operativa (runner) — la
        # selección as-of retiene al incumbente del registro salvo ventaja
        # material, para que el KPI publicado mida el mix que opera.
        # Memoria por línea (openspec 2026-11-10-registry-mode-memory):
        # el modo futuro encadena al último registro futuro.
        previous_run = _incumbente_previo(cfg, mode="futuro")
        sel_eval = (
            select_per_property(
                folds_eval,
                global_champion=bench_eval.champion,
                incumbent=(previous_run or {}).get("model_by_property"),
            )
            if "property" in folds_eval.columns
            else None
        )
        props_eval = sorted(dem["property"].dropna().unique())
        eval_models = {
            p: (
                sel_eval.by_property.get(p, bench_eval.champion)
                if sel_eval else bench_eval.champion
            )
            for p in props_eval
        }
        print(
            f"      campeón de la evaluación: {bench_eval.champion} | "
            f"por propiedad: {eval_models}"
        )
        eval_bt = per_property_backtest(
            dem, pick, cutoff, horizon=horizon, curve_params=curve_params,
            holiday_calendar=holiday_cal, model_by_property=eval_models,
            fold_metrics=folds_eval, cap=cap, fold_predictions=preds_eval,
            pool_long_tail=bool(
                ((cfg.monitoring or {}).get("bias_correction") or {}).get(
                    "pool_long_tail", False
                )
            ),
        )
        if eval_bt.empty:
            print("ERROR: el backtest previo al corte no produjo observaciones reales.", file=sys.stderr)
            return 1
        eval_frame = eval_bt
        print(
            f"      ventana {eval_bt['stay_date'].min().date()} -> "
            f"{eval_bt['stay_date'].max().date()} | n={len(eval_bt)} obs"
        )
    else:
        print("[3/5] Evaluación contra reales de la ventana del horizonte...")

    print("[4/5] Corrida end-to-end completa (campeón opera + backtest T-90..T-1)...")
    # registro entre corridas: habilita drift de métricas vs la corrida
    # anterior, re-entrenamiento con estado real, histéresis del campeón y
    # tracking vintage del forecast publicado
    registry_path = (cfg.monitoring or {}).get("registry_path") or None
    result = run_end_to_end(
        demand=demand_raw,
        # capacity crudo (post alias/exclusión): el gate de calidad ve la
        # fuente real — filas vacías incluidas — y el runner normaliza de
        # forma idempotente. Con el frame pre-normalizado, la basura de
        # exportación se caía en el dropna ANTES del gate y Sistemas no
        # se enteraba (spec data-ingestion: validar antes de entrenar).
        capacity=capacity_raw,
        pickup=pick,
        run_dir=Path("outputs") / "runs" / f"{run_kind}-{pd.Timestamp.now():%Y%m%d-%H%M}",
        config=cfg,
        cutoff=cutoff,
        actual=None if args.futuro else dem,
        sample_data=False,
        fold_metrics=folds,
        fold_predictions=fold_predictions,
        error_panel=error_panel,
        segment_fold_metrics=segment_folds,
        revenue_fold_metrics=revenue_folds,
        adr_fold_metrics=adr_folds,
        adr_fold_predictions=adr_preds,
        eval_frame=eval_frame,
        eval_models=eval_models,
        registry_path=registry_path,
        run_mode=run_kind,
    )

    # almacén consolidado para Power BI (openspec powerbi-consolidated-store)
    store_path = (cfg.monitoring or {}).get("powerbi_store_path") or ""
    if store_path:
        try:
            from src.reporting.powerbi_store import update_powerbi_store

            manifest = json.loads(Path(result.manifest_path).read_text(encoding="utf-8"))
            store_paths = update_powerbi_store(
                store_path,
                run_id=Path(result.manifest_path).parent.name,
                run_mode=run_kind,
                cutoff=cutoff,
                forecast_table=result.forecast_table,
                actual_demand=dem,
                capacity=cap,
                metrics=result.metrics,
                breakdowns=result.breakdowns,
                revenue_report=manifest.get("revenue") or {},
                model_by_property=result.model_by_property,
                holiday_calendar=holiday_cal,
            )
            print(f"Power BI:    almacén consolidado en {Path(store_path).resolve()} "
                  f"({len(store_paths)} archivos)")
        except Exception as exc:  # el almacén jamás rompe la corrida
            print(f"[aviso] no se pudo actualizar el almacén de Power BI: {exc}")

    checks = result.checks
    print(f"\nEntregables: {result.deliverables}")
    print(f"Manifiesto:  {result.manifest_path}")
    print(f"Campeón:     {result.champion}")
    print(f"Alertas capacidad: {len(result.capacity_alerts)}")
    print(
        f"Métricas reales: MAPE={result.metrics.get('mape', float('nan')):.2f}% "
        f"WMAPE={result.metrics.get('wmape', float('nan')):.4f}"
    )
    print(f"Criterios de aceptación: {'TODO OK' if checks.all_passed else checks.failures()}")
    print(f"Detalles: {checks.details}")
    print(f"Tiempo total: {time.time() - t0:.0f}s")
    return 0 if checks.all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
