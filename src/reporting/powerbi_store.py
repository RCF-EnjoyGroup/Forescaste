"""Almacén consolidado para Power BI (openspec powerbi-consolidated-store).

Modelo estrella en CSV, en una carpeta fija, que cada corrida actualiza:

- ``fact_forecast``  corrida × propiedad × fecha × segmento (acumulativo)
- ``fact_real``      propiedad × fecha × segmento: RN y revenue reales
- ``fact_capacidad`` propiedad × fecha
- ``fact_precision`` corrida × nivel (global, propiedad, banda de lead)
- ``dim_fecha``, ``dim_propiedad``, ``dim_segmento``

``fact_forecast`` nunca guarda la fila ALL (Power BI suma el total, sin
doble conteo) ni la capacidad (no es sumable por segmento). El real va
aparte para actualizarse solo a medida que pasan las fechas.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

TOTAL_SEGMENT = "Total"
REAL_HISTORY_DAYS = 730

FACT_FORECAST_COLS = [
    "run_id", "modo", "cutoff", "ultima_corrida",
    "property", "stay_date", "market_segment", "lead_days",
    "otb_rn", "fc_rn", "p10_rn", "p90_rn", "pickup_esperado_rn",
    "fc_revenue", "fc_adr", "modelo_rn", "modelo_adr", "revenue_publicado",
]
FACT_PRECISION_COLS = [
    "run_id", "modo", "cutoff", "ultima_corrida", "target", "nivel", "clave",
    "wmape", "mape", "bias", "mae", "n_obs",
]


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce")


def _date_str(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, errors="coerce").dt.strftime("%Y-%m-%d")


def build_fact_forecast(
    forecast_table: pd.DataFrame,
    *,
    run_id: str,
    run_mode: str,
    cutoff: pd.Timestamp,
    adr_model_by_property: dict[str, str] | None = None,
) -> pd.DataFrame:
    """Filas de la corrida: segmentos si los hay, si no una fila ``Total``."""
    fc = forecast_table.copy()
    if "market_segment" not in fc.columns:
        fc["market_segment"] = "ALL"
    seg = fc["market_segment"].astype(str)
    has_segments = bool((seg != "ALL").any())
    if has_segments:
        fc = fc.loc[seg != "ALL"].copy()
    else:
        fc = fc.copy()
        fc["market_segment"] = TOTAL_SEGMENT

    def col(name: str) -> pd.Series:
        return _num(fc[name]) if name in fc.columns else pd.Series(np.nan, index=fc.index)

    rev = col("final_forecast_revenue")
    fc_rn = col("final_forecast_rn")
    adr = col("adr_forecast")
    # sin ADR por fila (p. ej. segmentos) pero con revenue: ADR implícito
    adr = adr.where(adr.notna(), rev / fc_rn.replace(0, np.nan))
    otb = col("current_booked_rn")
    pickup = col("expected_pickup_rn")
    pickup = pickup.where(pickup.notna(), fc_rn - otb)
    adr_map = {str(k): str(v) for k, v in (adr_model_by_property or {}).items()}

    out = pd.DataFrame(
        {
            "run_id": str(run_id),
            "modo": str(run_mode),
            "cutoff": pd.Timestamp(cutoff).strftime("%Y-%m-%d"),
            "ultima_corrida": False,
            "property": fc["property"].astype(str),
            "stay_date": _date_str(fc["stay_date"]),
            "market_segment": fc["market_segment"].astype(str),
            "lead_days": col("lead_days"),
            "otb_rn": otb,
            "fc_rn": fc_rn,
            "p10_rn": col("p10_forecast"),
            "p90_rn": col("p90_forecast"),
            "pickup_esperado_rn": pickup,
            "fc_revenue": rev,
            "fc_adr": adr.where(rev.notna()),
            "modelo_rn": (
                fc["model_name"].astype(str) if "model_name" in fc.columns else ""
            ),
            "modelo_adr": fc["property"].astype(str).map(adr_map).fillna(""),
            "revenue_publicado": rev.notna(),
        }
    )
    if out["lead_days"].isna().all():
        out["lead_days"] = (
            pd.to_datetime(out["stay_date"]) - pd.Timestamp(cutoff)
        ).dt.days
    return out[FACT_FORECAST_COLS].reset_index(drop=True)


def build_fact_precision(
    *,
    run_id: str,
    run_mode: str,
    cutoff: pd.Timestamp,
    metrics: dict | None,
    breakdowns: dict[str, pd.DataFrame] | None,
    revenue_gate: dict | None = None,
) -> pd.DataFrame:
    base = {
        "run_id": str(run_id), "modo": str(run_mode),
        "cutoff": pd.Timestamp(cutoff).strftime("%Y-%m-%d"),
        "ultima_corrida": False,
    }
    rows: list[dict[str, Any]] = []

    def _row(target, nivel, clave, m):
        rows.append({
            **base, "target": target, "nivel": nivel, "clave": clave,
            **{k: m.get(k) for k in ("wmape", "mape", "bias", "mae", "n_obs")},
        })

    if metrics and metrics.get("wmape") is not None:
        _row("rn", "global", "portafolio", metrics)
    for nivel in ("property", "lead_band"):
        df = (breakdowns or {}).get(nivel)
        if df is None or df.empty or nivel not in df.columns:
            continue
        for _, r in df.iterrows():
            _row("rn", nivel, str(r[nivel]), r.to_dict())
    gate = revenue_gate or {}
    if gate.get("adr_wmape") is not None:
        _row("adr", "global", "portafolio",
             {"wmape": gate.get("adr_wmape"), "n_obs": gate.get("n_obs")})
    if gate.get("revenue_wmape") is not None:
        _row("revenue", "global", "portafolio",
             {"wmape": gate.get("revenue_wmape"), "n_obs": gate.get("n_obs")})
    hs = gate.get("high_season") or {}
    if hs.get("wmape") is not None:
        _row("adr", "temporada_alta", "+".join(hs.get("keys") or []),
             {"wmape": hs.get("wmape"), "bias": hs.get("bias"),
              "n_obs": hs.get("n_obs")})
    return pd.DataFrame(rows, columns=FACT_PRECISION_COLS)


def build_fact_real(actual_demand: pd.DataFrame, since: pd.Timestamp) -> pd.DataFrame:
    """RN y revenue reales por propiedad, fecha y segmento desde ``since``."""
    d = actual_demand.copy()
    d["stay_date"] = pd.to_datetime(d["stay_date"], errors="coerce")
    d = d.loc[d["stay_date"] >= pd.Timestamp(since)]
    if "market_segment" not in d.columns:
        d["market_segment"] = TOTAL_SEGMENT
    d["market_segment"] = d["market_segment"].fillna(TOTAL_SEGMENT).astype(str)
    if "room_revenue" not in d.columns:
        d["room_revenue"] = np.nan
    out = (
        d.groupby(["property", "stay_date", "market_segment"], as_index=False)
        .agg(real_rn=("room_nights", "sum"),
             real_revenue=("room_revenue", lambda s: s.sum(min_count=1)))
    )
    out["stay_date"] = out["stay_date"].dt.strftime("%Y-%m-%d")
    return out


def build_fact_capacidad(capacity: pd.DataFrame, since: pd.Timestamp) -> pd.DataFrame:
    c = capacity.copy()
    c["stay_date"] = pd.to_datetime(c["stay_date"], errors="coerce")
    c = c.loc[c["stay_date"] >= pd.Timestamp(since)]
    out = c.groupby(["property", "stay_date"], as_index=False)["capacity"].max()
    out["stay_date"] = out["stay_date"].dt.strftime("%Y-%m-%d")
    return out.rename(columns={"capacity": "capacidad"})


def build_dim_fecha(dates: pd.Series, holiday_calendar: Any = None) -> pd.DataFrame:
    ds = pd.to_datetime(pd.Series(dates), errors="coerce").dropna()
    if ds.empty:
        return pd.DataFrame(columns=["fecha"])
    rng = pd.date_range(ds.min(), ds.max(), freq="D")
    dias = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
    out = pd.DataFrame({"fecha": rng})
    out["anio"] = out["fecha"].dt.year
    out["mes"] = out["fecha"].dt.month
    out["anio_mes"] = out["fecha"].dt.strftime("%Y-%m")
    out["semana_iso"] = out["fecha"].dt.isocalendar().week.astype(int)
    out["dia_semana_num"] = out["fecha"].dt.dayofweek + 1
    out["dia_semana"] = out["fecha"].dt.dayofweek.map(dict(enumerate(dias)))
    out["fin_de_semana"] = out["fecha"].dt.dayofweek.isin([4, 5])  # noches vie y sáb
    if holiday_calendar is not None:
        out["es_feriado"] = out["fecha"].map(holiday_calendar.is_holiday)
        out["ventana_feriado"] = out["fecha"].map(
            lambda d: holiday_calendar.window_key(d) or ""
        )
    else:
        out["es_feriado"] = False
        out["ventana_feriado"] = ""
    out["fecha"] = out["fecha"].dt.strftime("%Y-%m-%d")
    return out


def _upsert(path: Path, new: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Reemplaza las filas del ``run_id`` y recalcula ``ultima_corrida``."""
    if path.exists():
        old = pd.read_csv(path, dtype={"run_id": str, "modo": str})
        old = old.loc[~old["run_id"].isin(set(new["run_id"]))]
        frames = [f for f in (old, new) if not f.empty]
        df = pd.concat(frames, ignore_index=True) if frames else new.copy()
    else:
        df = new.copy()
    if not df.empty:
        last = (
            df[["modo", "run_id", "cutoff"]].drop_duplicates()
            .sort_values(["modo", "run_id"])
            .groupby("modo")["run_id"].last()
        )
        df["ultima_corrida"] = df["run_id"].isin(set(last.values))
    for c in columns:
        if c not in df.columns:
            df[c] = np.nan
    return df[columns]


def update_powerbi_store(
    store_dir: str | Path,
    *,
    run_id: str,
    run_mode: str,
    cutoff: pd.Timestamp,
    forecast_table: pd.DataFrame,
    actual_demand: pd.DataFrame,
    capacity: pd.DataFrame,
    metrics: dict | None = None,
    breakdowns: dict[str, pd.DataFrame] | None = None,
    revenue_report: dict | None = None,
    model_by_property: dict[str, str] | None = None,
    holiday_calendar: Any = None,
) -> dict[str, Path]:
    """Escribe/actualiza los 7 archivos del almacén y devuelve sus rutas."""
    store = Path(store_dir)
    store.mkdir(parents=True, exist_ok=True)
    rev = dict(revenue_report or {})
    adr_models = dict(rev.get("adr_model_by_property") or {})
    paths = {
        name: store / f"{name}.csv"
        for name in (
            "fact_forecast", "fact_real", "fact_capacidad", "fact_precision",
            "dim_fecha", "dim_propiedad", "dim_segmento",
        )
    }

    fact = _upsert(
        paths["fact_forecast"],
        build_fact_forecast(
            forecast_table, run_id=run_id, run_mode=run_mode, cutoff=cutoff,
            adr_model_by_property=adr_models,
        ),
        FACT_FORECAST_COLS,
    )
    prec = _upsert(
        paths["fact_precision"],
        build_fact_precision(
            run_id=run_id, run_mode=run_mode, cutoff=cutoff, metrics=metrics,
            breakdowns=breakdowns, revenue_gate=rev.get("gate"),
        ),
        FACT_PRECISION_COLS,
    )
    since = pd.to_datetime(fact["cutoff"]).min() - pd.Timedelta(days=REAL_HISTORY_DAYS)
    real = build_fact_real(actual_demand, since)
    # segmentos sin pronóstico propio (guarda de volumen): su volumen real
    # lo absorben en el forecast los segmentos modelados de la propiedad;
    # el total por propiedad es exacto, el desglose se lee con esta marca
    last_fc = fact.loc[fact["ultima_corrida"].astype(bool)]
    modeled = set(zip(last_fc["property"].astype(str), last_fc["market_segment"].astype(str)))
    real["segmento_modelado"] = [
        (str(p), str(s)) in modeled
        for p, s in zip(real["property"], real["market_segment"])
    ]
    cap = build_fact_capacidad(capacity, since)
    cap = cap.loc[cap["stay_date"] <= fact["stay_date"].max()] if len(fact) else cap

    all_dates = pd.concat(
        [fact["stay_date"], real["stay_date"], cap["stay_date"]], ignore_index=True
    )
    dim_fecha = build_dim_fecha(all_dates, holiday_calendar)

    props = sorted(
        set(fact["property"].astype(str)) | set(real["property"].astype(str))
    )
    dim_prop = pd.DataFrame({"property": props})
    dim_prop["modelo_rn"] = dim_prop["property"].map(
        {str(k): str(v) for k, v in (model_by_property or {}).items()}
    ).fillna("")
    dim_prop["modelo_adr"] = dim_prop["property"].map(
        {str(k): str(v) for k, v in adr_models.items()}
    ).fillna("")
    latest_cap = (
        cap.sort_values("stay_date").groupby("property")["capacidad"].last()
        if len(cap) else pd.Series(dtype=float)
    )
    dim_prop["capacidad_actual"] = dim_prop["property"].map(latest_cap)

    segs = sorted(
        set(fact["market_segment"].astype(str)) | set(real["market_segment"].astype(str))
    )
    dim_seg = pd.DataFrame({"market_segment": segs})

    for name, frame in (
        ("fact_forecast", fact), ("fact_real", real), ("fact_capacidad", cap),
        ("fact_precision", prec), ("dim_fecha", dim_fecha),
        ("dim_propiedad", dim_prop), ("dim_segmento", dim_seg),
    ):
        frame.to_csv(paths[name], index=False, encoding="utf-8")
    return paths
