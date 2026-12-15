"""Salidas de forecast (spec ``reporting``, tasks 9.1–9.4).

- 9.1 tabla final con las columnas obligatorias del spec.
- 9.2 columnas extendidas cuando la información lo permite.
- 9.3 dataset listo para Power BI (forecast / accuracy / pickup / modelo).
- 9.4 los 7 KPIs ejecutivos.
"""

from __future__ import annotations

from typing import Iterable

import numpy as np
import pandas as pd

from src.data.dates import parse_dates_flexible

from src.evaluation.metrics import compute_metrics

# spec reporting §26 — columnas obligatorias
REQUIRED_COLUMNS = [
    "property",
    "stay_date",
    "forecast_date",
    "lead_days",
    "current_booked_rn",
    "capacity",
    "raw_forecast_rn",
    "final_forecast_rn",
    "p10_forecast",
    "p50_forecast",
    "p90_forecast",
    "model_name",
    "model_version",
    "forecast_run_timestamp",
]

# Contrato de segmento y revenue (cambio add-segment-revenue-forecast):
# la tabla construida siempre incluye market_segment y, cuando la corrida
# tiene datos de ingreso, las columnas de revenue. La validación las revisa
# SOLO si están presentes (una tabla armada a mano sin ellas sigue siendo
# válida para el contrato core de Room Nights).
SEGMENT_COLUMNS = ["market_segment", "segment_rn_share"]
REVENUE_COLUMNS = [
    "raw_forecast_revenue", "final_forecast_revenue", "p10_revenue",
    "p50_revenue", "p90_revenue", "adr_forecast", "revenue_model_name",
    "revenue_model_version", "revenue_bias",
]

# columnas extendidas (solo cuando la información lo permite)
EXTENDED_COLUMNS = [
    "historical_same_day_rn",
    "expected_pickup_rn",
    "pickup_rate",
    "forecast_occupancy",
    "forecast_bias",
    "confidence_level",
    # corrección de bias por (propiedad, banda) aplicada al punto (1.0 = sin
    # corrección); evidencia de folds del forecast operativo
    "bias_correction_factor",
]


def build_forecast_table(df: pd.DataFrame) -> pd.DataFrame:
    """9.1 — Construye la tabla final validando columnas obligatorias.

    Las columnas obligatorias ausentes se crean como NaN y se reporta en
    ``_missing_required``; el caller debe verificar. Las extendidas solo se
    agregan si existen en la entrada (spec: "cuando sea posible").
    """
    out = df.copy()
    if "stay_date" in out.columns:
        out["stay_date"] = parse_dates_flexible(out["stay_date"])

    if "market_segment" not in out.columns:
        out["market_segment"] = "ALL"
    else:
        out["market_segment"] = out["market_segment"].fillna("ALL")
    missing = [c for c in REQUIRED_COLUMNS if c not in out.columns]
    for col in missing:
        out[col] = np.nan

    present_extended = [c for c in EXTENDED_COLUMNS if c in df.columns]
    present_contract = [c for c in SEGMENT_COLUMNS + REVENUE_COLUMNS if c in out.columns]
    out["_missing_required"] = ",".join(missing) if missing else ""
    out["_present_extended"] = ",".join(present_extended)
    return out[
        REQUIRED_COLUMNS + present_contract + present_extended
        + ["_missing_required", "_present_extended"]
    ]


def validate_forecast_table(table: pd.DataFrame) -> list[str]:
    """Devuelve la lista de problemas (vacía = tabla conforme al spec)."""
    problems: list[str] = []
    for col in REQUIRED_COLUMNS:
        if col not in table.columns:
            problems.append(f"columna obligatoria ausente: {col}")
    if table.empty:
        problems.append("tabla de forecast vacía")
        return problems

    # nulos en columnas obligatorias no-nulas (excepto intervalos si el modelo no los tiene)
    always_required = [
        "property", "market_segment", "stay_date", "forecast_date", "lead_days",
        "capacity", "raw_forecast_rn", "final_forecast_rn",
        "model_name", "forecast_run_timestamp",
    ]
    for col in always_required:
        if col in table.columns and table[col].isna().any():
            n = int(table[col].isna().sum())
            problems.append(f"columna obligatoria con {n} nulos: {col}")

    has_segment = "market_segment" in table.columns
    total = (
        table.loc[table["market_segment"] == "ALL"] if has_segment else table
    )

    # invariantes numéricas (fila total): piso de booked + techo de capacidad
    if {"raw_forecast_rn", "capacity", "final_forecast_rn"} <= set(table.columns):
        cap_all = pd.to_numeric(table["capacity"], errors="coerce")
        fin_all = pd.to_numeric(table["final_forecast_rn"], errors="coerce")
        if not (fin_all <= cap_all + 1e-9).all():
            problems.append("final_forecast_rn excede la capacidad")
        raw = pd.to_numeric(total["raw_forecast_rn"], errors="coerce")
        cap = pd.to_numeric(total["capacity"], errors="coerce")
        fin = pd.to_numeric(total["final_forecast_rn"], errors="coerce")
        if "current_booked_rn" in total.columns:
            booked = pd.to_numeric(total["current_booked_rn"], errors="coerce")
            # NaN en booked → sin piso → esperado = min(raw, cap)
            has_booked = np.isfinite(booked)
            floored = np.where(has_booked, np.maximum(raw, booked), raw)
            esperado = np.minimum(floored, cap)
        else:
            esperado = np.minimum(raw, cap)
        if not np.allclose(fin, esperado, equal_nan=True):
            problems.append(
                "final_forecast_rn no coincide con min(max(raw, booked), capacity)"
            )

    # la suma de segmentos reconcilia con la fila total de cada fecha
    if has_segment and {"property", "stay_date", "final_forecast_rn"} <= set(table.columns):
        rows = table.loc[table["market_segment"] != "ALL"]
        if not rows.empty:
            keys = ["property", "stay_date"]
            tot = (
                total.drop_duplicates(keys)
                .set_index(keys)["final_forecast_rn"]
                .rename("total")
            )
            segs = rows.groupby(keys)["final_forecast_rn"].sum().rename("segmentos")
            joined = pd.concat([tot, segs], axis=1)
            tol = joined["total"].abs().clip(lower=1.0) * 1e-6
            bad = (joined["total"] - joined["segmentos"]).abs() > tol
            if bool(bad.fillna(True).any()):
                problems.append(
                    f"segmentos no reconcilian con el total en {int(bad.fillna(True).sum())} fechas"
                )

    # contrato de revenue: banda monotónica y ADR consistente con el punto
    if {"p10_revenue", "p50_revenue", "p90_revenue"} <= set(table.columns):
        p10 = pd.to_numeric(table["p10_revenue"], errors="coerce")
        p50 = pd.to_numeric(table["p50_revenue"], errors="coerce")
        p90 = pd.to_numeric(table["p90_revenue"], errors="coerce")
        mono = (p10 <= p50 + 1e-9) & (p50 <= p90 + 1e-9)
        if bool(((~mono) & p10.notna() & p50.notna() & p90.notna()).any()):
            problems.append("banda de revenue no monotónica (p10 <= p50 <= p90)")
        if {"adr_forecast", "final_forecast_revenue", "final_forecast_rn"} <= set(table.columns):
            adr = pd.to_numeric(table["adr_forecast"], errors="coerce")
            rev = pd.to_numeric(table["final_forecast_revenue"], errors="coerce")
            rn = pd.to_numeric(table["final_forecast_rn"], errors="coerce")
            implied = adr * rn
            bad = rev.notna() & adr.notna() & (rn > 0) & (
                (implied - rev).abs() > rev.abs().clip(lower=1.0) * 1e-6
            )
            if bool(bad.any()):
                problems.append(
                    f"ADR inconsistente con revenue/RN en {int(bad.sum())} filas"
                )
    return problems


# --------------------------------------------------------------------------
# 9.2 — presencia/ausencia de extendidas según disponibilidad
# --------------------------------------------------------------------------


def extended_presence(table: pd.DataFrame) -> dict[str, bool]:
    return {c: (c in table.columns) for c in EXTENDED_COLUMNS}


# --------------------------------------------------------------------------
# 9.3 — dataset Power BI
# --------------------------------------------------------------------------


POWERBI_AREAS = {
    "forecast": [
        "property", "stay_date", "final_forecast_rn", "actual_rn",
        "variance", "variance_pct", "forecast_occupancy", "capacity",
        "final_forecast_revenue", "adr_forecast",
    ],
    "accuracy": [
        "property", "stay_date", "lead_band", "mape", "wmape", "mae",
        "rmse", "bias", "breakdown",
    ],
    "pickup": [
        "property", "stay_date", "current_booked_rn", "expected_pickup_rn",
        "pickup_pct", "lead_days",
    ],
    "segment": [
        "property", "stay_date", "market_segment", "final_forecast_rn",
        "segment_rn_share", "segment_mix_rn", "final_forecast_revenue",
        "segment_mix_revenue", "model_name",
    ],
    "model": [
        "model_name", "model_version", "is_champion", "is_challenger",
        "adr_champion",
    ],
}


def build_powerbi_dataset(
    forecast: pd.DataFrame,
    accuracy: pd.DataFrame | None = None,
    pickup: pd.DataFrame | None = None,
    models: pd.DataFrame | None = None,
    segment: pd.DataFrame | None = None,
) -> dict[str, pd.DataFrame]:
    """9.3 — Tablas planas, una por área del dashboard.

    El área forecast se queda en el total (fila ALL): sumar el desglose por
    segmento duplicaría las Room Nights. El desglose vive en el área
    segment, con su mix calculado sobre las propias filas del segmento.
    """
    fc = forecast.copy()
    if "market_segment" in fc.columns:
        fc = fc.loc[fc["market_segment"] == "ALL"].copy()
    if "stay_date" in fc.columns:
        fc["stay_date"] = parse_dates_flexible(fc["stay_date"]).dt.strftime("%Y-%m-%d")

    # Variance / Variance % cuando existan reales
    if "actual_rn" in fc.columns:
        fc["variance"] = pd.to_numeric(fc["final_forecast_rn"], errors="coerce") - pd.to_numeric(
            fc["actual_rn"], errors="coerce"
        )
        fc["variance_pct"] = np.where(
            pd.to_numeric(fc["actual_rn"], errors="coerce") != 0,
            fc["variance"] / pd.to_numeric(fc["actual_rn"], errors="coerce").replace(0, np.nan),
            np.nan,
        )
    else:
        fc["variance"] = np.nan
        fc["variance_pct"] = np.nan

    forecast_area = fc[
        [c for c in POWERBI_AREAS["forecast"] if c in fc.columns]
    ].copy()
    for c in POWERBI_AREAS["forecast"]:
        if c not in forecast_area.columns:
            forecast_area[c] = np.nan

    out: dict[str, pd.DataFrame] = {"forecast": forecast_area}

    out["accuracy"] = _area_frame(accuracy, POWERBI_AREAS["accuracy"])

    pick = pickup.copy() if pickup is not None else pd.DataFrame()
    if not pick.empty and {"current_booked_rn", "expected_pickup_rn"} <= set(pick.columns):
        booked = pd.to_numeric(pick["current_booked_rn"], errors="coerce")
        final = booked + pd.to_numeric(pick["expected_pickup_rn"], errors="coerce")
        pick["pickup_pct"] = np.where(
            final != 0, pd.to_numeric(pick["expected_pickup_rn"], errors="coerce") / final.replace(0, np.nan),
            np.nan,
        )
    out["pickup"] = _area_frame(pick, POWERBI_AREAS["pickup"])

    out["model"] = _area_frame(models, POWERBI_AREAS["model"])
    if segment is not None:
        out["segment"] = _segment_area(segment)
    return out


def _segment_area(segment: pd.DataFrame | None) -> pd.DataFrame:
    """Área segmento del dashboard: mix RN/revenue por fila de segmento."""
    cols = POWERBI_AREAS["segment"]
    if segment is None or segment.empty:
        return pd.DataFrame(columns=cols)
    out = segment.copy()
    if "market_segment" in out.columns:
        out = out.loc[out["market_segment"] != "ALL"].copy()
    if "stay_date" in out.columns:
        out["stay_date"] = parse_dates_flexible(out["stay_date"]).dt.strftime("%Y-%m-%d")
    keys = [c for c in ("property", "stay_date") if c in out.columns]
    if keys and "final_forecast_rn" in out.columns:
        tot = out.groupby(keys)["final_forecast_rn"].transform("sum")
        out["segment_mix_rn"] = out["final_forecast_rn"] / tot.replace(0, np.nan)
    if keys and "final_forecast_revenue" in out.columns:
        totr = out.groupby(keys)["final_forecast_revenue"].transform("sum")
        out["segment_mix_revenue"] = out["final_forecast_revenue"] / totr.replace(0, np.nan)
    for c in cols:
        if c not in out.columns:
            out[c] = np.nan
    return out[cols]


def _area_frame(df: pd.DataFrame | None, columns: list[str]) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=columns)
    out = df.copy()
    if "stay_date" in out.columns:
        out["stay_date"] = parse_dates_flexible(out["stay_date"]).dt.strftime("%Y-%m-%d")
    for c in columns:
        if c not in out.columns:
            out[c] = np.nan
    return out[[c for c in columns]]


# --------------------------------------------------------------------------
# 9.4 — KPIs ejecutivos
# --------------------------------------------------------------------------


def executive_kpis(
    forecast: pd.DataFrame,
    *,
    actual: pd.DataFrame | None = None,
    previous_forecast: pd.DataFrame | None = None,
    expected_pickup_total: float | None = None,
) -> dict[str, float]:
    """Los KPIs del spec: los 7 de RN + room revenue, ADR y RevPAR."""
    if "market_segment" in forecast.columns:
        # el total es la fila ALL: sumar segmentos duplicaría las RN
        forecast = forecast.loc[forecast["market_segment"] == "ALL"]
    fc = pd.to_numeric(forecast["final_forecast_rn"], errors="coerce")

    kpis: dict[str, float] = {}
    kpis["forecast_room_nights"] = float(fc.sum())

    # Forecast Occupancy = RN / Capacity
    if "capacity" in forecast.columns:
        cap = pd.to_numeric(forecast["capacity"], errors="coerce")
        kpis["forecast_occupancy"] = (
            float(fc.sum() / cap.sum()) if cap.sum() else float("nan")
        )
        # Capacity Utilization: misma base con la capacidad disponible
        kpis["capacity_utilization"] = kpis["forecast_occupancy"]
    else:
        kpis["forecast_occupancy"] = float("nan")
        kpis["capacity_utilization"] = float("nan")

    # Room Revenue / ADR / RevPAR (null si el target de revenue está apagado)
    rev = (
        pd.to_numeric(forecast["final_forecast_revenue"], errors="coerce")
        if "final_forecast_revenue" in forecast.columns
        else None
    )
    if rev is not None and rev.notna().any():
        kpis["forecast_room_revenue"] = float(rev.sum())
        kpis["adr"] = float(rev.sum() / fc.sum()) if fc.sum() else float("nan")
        cap_sum = (
            pd.to_numeric(forecast["capacity"], errors="coerce").sum()
            if "capacity" in forecast.columns
            else 0.0
        )
        kpis["revpar"] = float(rev.sum() / cap_sum) if cap_sum else float("nan")
    else:
        kpis["forecast_room_revenue"] = float("nan")
        kpis["adr"] = float("nan")
        kpis["revpar"] = float("nan")

    # Accuracy WMAPE / MAE / Bias cuando hay reales
    if actual is not None and not actual.empty:
        merged = _align_actual(forecast, actual)
        m = compute_metrics(merged["_actual"], merged["_forecast"])
        kpis["forecast_accuracy_wmape"] = m.wmape
        kpis["forecast_accuracy_mape"] = m.mape
        kpis["forecast_bias"] = m.bias
        kpis["mape_excluded_zero_actual"] = float(m.n_mape_excluded)
    else:
        kpis["forecast_accuracy_wmape"] = float("nan")
        kpis["forecast_accuracy_mape"] = float("nan")
        kpis["forecast_bias"] = float("nan")
        kpis["mape_excluded_zero_actual"] = 0.0

    # Expected Pickup
    if expected_pickup_total is not None:
        kpis["expected_pickup"] = float(expected_pickup_total)
    elif "expected_pickup_rn" in forecast.columns:
        kpis["expected_pickup"] = float(
            pd.to_numeric(forecast["expected_pickup_rn"], errors="coerce").sum()
        )
    else:
        kpis["expected_pickup"] = float("nan")

    # Forecast vs Previous Forecast
    if previous_forecast is not None and not previous_forecast.empty:
        prev = pd.to_numeric(previous_forecast["final_forecast_rn"], errors="coerce").sum()
        kpis["forecast_vs_previous"] = float(fc.sum()) - float(prev)
        kpis["forecast_vs_previous_pct"] = (
            float((fc.sum() - prev) / prev) if prev else float("nan")
        )
    else:
        kpis["forecast_vs_previous"] = float("nan")
        kpis["forecast_vs_previous_pct"] = float("nan")

    return kpis


def _align_actual(forecast: pd.DataFrame, actual: pd.DataFrame) -> pd.DataFrame:
    keys = [c for c in ("property", "stay_date") if c in forecast.columns and c in actual.columns]
    f = forecast.copy()
    a = actual.copy()
    f["_forecast"] = pd.to_numeric(f["final_forecast_rn"], errors="coerce")
    if "room_nights" in a.columns:
        a["_actual"] = pd.to_numeric(a["room_nights"], errors="coerce")
    elif "actual_rn" in a.columns:
        a["_actual"] = pd.to_numeric(a["actual_rn"], errors="coerce")
    else:
        raise KeyError("actual debe tener 'room_nights' o 'actual_rn'")
    f["stay_date"] = parse_dates_flexible(f["stay_date"])
    a["stay_date"] = parse_dates_flexible(a["stay_date"])
    return f.merge(a[keys + ["_actual"]], on=keys, how="inner").dropna(subset=["_actual", "_forecast"])
