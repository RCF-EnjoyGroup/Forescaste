"""Desgloses de precisión (spec ``evaluation``, tasks 6.4/6.5).

- Por banda de lead: 90+, 60–89, 30–59, 14–29, 7–13, 3–6, 1–2 (cada
  observación cae en EXACTAMENTE una banda).
- Por propiedad: MAPE/WMAPE/MAE/RMSE/Bias por property.
- Por estacionalidad: mes, día de semana, weekend vs weekday, temporadas.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data.dates import parse_dates_flexible
from src.evaluation.metrics import MetricResult, compute_metrics

LEAD_BINS = [-np.inf, 2, 6, 13, 29, 59, 89, np.inf]
LEAD_LABELS = ["1-2", "3-6", "7-13", "14-29", "30-59", "60-89", "90+"]

SEASON_MAP = {
    12: "high",
    1: "high",
    2: "high",
    3: "shoulder",
    4: "shoulder",
    5: "shoulder",
    10: "shoulder",
    11: "shoulder",
    6: "low",
    7: "low",
    8: "low",
    9: "low",
}


def season_of_stay(dates: pd.Series) -> pd.Series:
    """Temporada del stay por calendario (high/shoulder/low).

    Fuente única de la definición (compartida con el desglose de
    estacionalidad del reporte): 12/1/2 high, 3/4/5/10/11 shoulder,
    6-9 low. Dimensión conocible a-priori (solo calendario, sin
    lookahead) — alimenta las celdas estacionales de calibración de
    banda y bias.
    """
    return parse_dates_flexible(pd.Series(dates)).dt.month.map(SEASON_MAP)


def lead_band(lead_days) -> str:
    """Asigna una banda de lead a una observación (exactamente una)."""
    lead = float(lead_days)
    if lead <= 2:
        return "1-2"
    if lead <= 6:
        return "3-6"
    if lead <= 13:
        return "7-13"
    if lead <= 29:
        return "14-29"
    if lead <= 59:
        return "30-59"
    if lead <= 89:
        return "60-89"
    return "90+"


# Rabillo largo: las bandas que comparten celda de CALIBRACIÓN del sesgo.
# Con 4 folds × 90d de horizonte, ``90+`` produce 4 observaciones por
# propiedad (1 día de horizonte × 4 folds) — siempre bajo ``min_obs`` —
# mientras ``60-89`` produce ~120. Agrupar deja el sesgo del lead 90 sin
# corregir (defecto observado en real-20261111-0842: sesgo +16.9% a 90+).
LONG_TAIL_BANDS = ("60-89", "90+")
LONG_TAIL_CAL_BAND = "60+"


def calibration_band(lead_days) -> str:
    """Banda de CALIBRACIÓN (no de reporte) de una observación.

    El rabillo largo (leads >= 60) comparte UNA celda de estimación: la
    física de reserva es la misma (el on-the-books cubre poco y el pickup
    esperado domina el punto) y la muestra del lead 90 aislada es
    inusable. El factor se estima agrupado y se publica EXPANDIDO a las
    bandas canónicas, de modo que el reporte y el manifiesto no cambian
    de forma. Para leads <= 59 devuelve la banda canónica.
    """
    band = lead_band(lead_days)
    return LONG_TAIL_CAL_BAND if band in LONG_TAIL_BANDS else band


def interval_coverage(
    df: pd.DataFrame,
    property_col: str = "property",
    actual_col: str = "actual",
    p10_col: str = "p10_forecast",
    p90_col: str = "p90_forecast",
    lead_col: str = "lead_days",
    nominal: float = 0.80,
) -> dict | None:
    """Cobertura empírica de la banda P10–P90 sobre la ventana evaluada.

    Una banda honesta contiene el ``nominal`` (80%) de los reales; la
    cobertura por propiedad y banda de lead expresa dónde la banda está
    mal calibrada (sub-cobre = P90 demasiado estrecho para esa celda;
    sobre-cubre = banda desperdiciada). Requiere ``p10``/``p90`` sobre la
    MISMA ventana que los reales (corrida de verificación); sin banda
    disponible devuelve ``None`` (corrida futura: la banda se publica sobre
    el horizonte, que todavía no tiene reales).
    """
    cols = {actual_col, p10_col, p90_col}
    if not cols <= set(df.columns):
        return None
    work = df.copy()
    for c in cols:
        work[c] = pd.to_numeric(work[c], errors="coerce")
    work = work.dropna(subset=[actual_col, p10_col, p90_col])
    if work.empty:
        return None
    in_band = (work[actual_col] >= work[p10_col]) & (work[actual_col] <= work[p90_col])

    def _cover(frame: pd.DataFrame, flags: pd.Series) -> dict:
        return {
            "coverage": float(flags.mean()),
            "n_obs": int(len(frame)),
            "nominal": float(nominal),
        }

    by_property: list[dict] = []
    for prop, grp_flags in in_band.groupby(work[property_col], observed=True):
        row = {"property": str(prop)}
        row.update(_cover(work.loc[grp_flags.index], grp_flags))
        by_property.append(row)

    by_band: list[dict] = []
    bands = work[lead_col].map(lead_band) if lead_col in work.columns else None
    if bands is not None:
        for band, grp_flags in in_band.groupby(bands, observed=True):
            row = {"lead_band": str(band)}
            row.update(_cover(work.loc[grp_flags.index], grp_flags))
            by_band.append(row)

    # matriz (propiedad × banda): la celda exacta donde la banda está mal
    # calibrada — el desglose marginal (solo propiedad, solo banda) puede
    # promediar dos miscalibraciones opuestas
    by_cell: list[dict] = []
    if bands is not None:
        for (prop, band), grp_flags in in_band.groupby(
            [work[property_col], bands], observed=True
        ):
            row = {"property": str(prop), "lead_band": str(band)}
            row.update(_cover(work.loc[grp_flags.index], grp_flags))
            by_cell.append(row)
        by_cell = sorted(by_cell, key=lambda r: (r["property"], r["lead_band"]))

    return {
        "global": _cover(work, in_band),
        "by_property": sorted(by_property, key=lambda r: r["property"]),
        "by_lead_band": sorted(by_band, key=lambda r: r["lead_band"]),
        "by_property_lead_band": by_cell,
    }


def learn_band_calibration(
    df: pd.DataFrame,
    *,
    property_col: str = "property",
    actual_col: str = "actual",
    p10_col: str = "p10_forecast",
    p50_col: str = "p50_forecast",
    p90_col: str = "p90_forecast",
    nominal: float = 0.80,
    min_obs: int = 60,
    shrinkage: int = 30,
    clip: tuple[float, float] = (0.60, 1.50),
    step: float = 0.01,
) -> dict:
    """Factor de banda por propiedad que devuelve la cobertura al nominal.

    Knob openspec 2026-11-09-band-calibration, lado del APRENDIZAJE: se
    mide sobre la ventana de una corrida EVALUABLE (esta misma muestra con
    reales), nunca sobre los folds — verificado en real-20261106-1323, el
    k necesario para volver al 80% va de 0.64 a 1.25 por propiedad y los
    folds del año previo dan el signo inverso.

    Por propiedad con al menos ``min_obs`` observaciones evaluables (IC95
    de la cobertura ±8.3pp con n≈90: por debajo de eso el factor persigue
    ruido), ``k`` = el mínimo de la grilla ``[clip_lo, clip_hi]`` que
    escala el semiancho alrededor del punto hasta que la cobertura
    empírica alcanza ``nominal``; el factor publicado lleva shrink
    ``n/(n+shrinkage)`` hacia 1.0 y se recorta a ``clip``. Propiedades sin
    evidencia suficiente quedan fuera del resultado (el consumidor las
    trata como k=1).
    """
    cols = {actual_col, p10_col, p90_col}
    if not cols <= set(df.columns):
        return {"k_by_property": {}, "detail": []}
    work = df.copy()
    for c in sorted((cols | {p50_col}) & set(df.columns)):
        work[c] = pd.to_numeric(work[c], errors="coerce")
    work = work.dropna(subset=sorted(cols))
    if work.empty:
        return {"k_by_property": {}, "detail": []}
    # punto de anclaje: p50 cuando existe (banda anclada al punto); si no,
    # el centro de la banda publicada
    center = (
        work[p50_col]
        if p50_col in work.columns
        else (work[p10_col] + work[p90_col]) / 2.0
    )
    half = (
        ((work[p90_col] - center) + (center - work[p10_col])) / 2.0
    ).clip(lower=1e-9)
    lo_k, hi_k = min(clip), max(clip)

    k_by_property: dict[str, float] = {}
    detail: list[dict] = []
    for prop, grp in work.groupby(work[property_col].astype(str), observed=True) if property_col in work.columns else []:
        n = int(len(grp))
        cov0 = float(
            ((grp[actual_col] >= grp[p10_col]) & (grp[actual_col] <= grp[p90_col])).mean()
        )
        k_final: float | None = None
        if n >= min_obs:
            center_g = center.loc[grp.index]
            half_g = half.loc[grp.index]
            actual_g = grp[actual_col]
            if cov0 < nominal - 1e-9:
                # sub-cobertura: ensanchar hasta alcanzar el nominal
                k = lo_k
                while k <= hi_k + 1e-9:
                    if (
                        (
                            (actual_g >= center_g - k * half_g)
                            & (actual_g <= center_g + k * half_g)
                        ).mean()
                        >= nominal
                    ):
                        k_final = round(float(k), 4)
                        break
                    k = round(k + step, 4)
            else:
                # sobre-cobertura: angostar hasta que empiece a perder
                k = 1.0
                while k > lo_k - 1e-9:
                    if (
                        (
                            (actual_g >= center_g - k * half_g)
                            & (actual_g <= center_g + k * half_g)
                        ).mean()
                        < nominal
                    ):
                        k_final = round(float(k + step), 4)
                        break
                    k = round(k - step, 4)
                if k_final is None:
                    k_final = round(lo_k, 4)
        if k_final is not None:
            k_eff = round(
                min(
                    max(1.0 + (k_final - 1.0) * (n / (n + max(shrinkage, 0))), lo_k),
                    hi_k,
                ),
                4,
            )
            k_by_property[str(prop)] = k_eff
            detail.append(
                {
                    "property": str(prop),
                    "n_obs": n,
                    "coverage": cov0,
                    "k": k_final,
                    "k_shrunk": k_eff,
                    "nominal": float(nominal),
                }
            )
    return {"k_by_property": k_by_property, "detail": sorted(detail, key=lambda r: r["property"])}


def _metrics_by(
    df: pd.DataFrame,
    group_cols: list[str],
    actual_col: str = "actual",
    forecast_col: str = "forecast",
) -> pd.DataFrame:
    rows = []
    grouper = group_cols[0] if len(group_cols) == 1 else group_cols
    # observed=True evita grupos vacíos en columnas categóricas (p. ej. season)
    for keys, grp in df.groupby(grouper, dropna=False, observed=True):
        if grp.empty:
            continue
        if not isinstance(keys, tuple):
            keys = (keys,)
        if any(pd.isna(k) for k in keys):
            continue
        a = pd.to_numeric(grp[actual_col], errors="coerce")
        f = pd.to_numeric(grp[forecast_col], errors="coerce")
        if not (np.isfinite(a) & np.isfinite(f)).any():
            continue  # grupo sin pares válidos (no es un error: se omite)
        m = compute_metrics(grp[actual_col], grp[forecast_col])
        row = dict(zip(group_cols, keys))
        row.update(
            {
                "mape": m.mape,
                "wmape": m.wmape,
                "mae": m.mae,
                "rmse": m.rmse,
                "bias": m.bias,
                "n_obs": m.n_obs,
                "n_mape_excluded": m.n_mape_excluded,
            }
        )
        rows.append(row)
    return pd.DataFrame(rows)


def metrics_by_lead_band(
    df: pd.DataFrame,
    lead_col: str = "lead_days",
    actual_col: str = "actual",
    forecast_col: str = "forecast",
) -> pd.DataFrame:
    """6.4 — MAPE/WMAPE/Bias por banda de lead; partición exacta de obs."""
    work = df.copy()
    work["_lead_band"] = work[lead_col].map(lead_band)
    # partición exacta: toda observación cae en una banda conocida
    unknown = work["_lead_band"].isna()
    if unknown.any():
        raise ValueError(f"{int(unknown.sum())} observaciones con lead no clasificable")
    out = _metrics_by(work, ["_lead_band"], actual_col, forecast_col)
    out = out.rename(columns={"_lead_band": "lead_band"})
    out["lead_band"] = pd.Categorical(
        out["lead_band"], categories=LEAD_LABELS, ordered=True
    )
    # cobertura: la suma de n_obs coincide con el total
    assert int(out["n_obs"].sum()) == len(work), (
        "las bandas no particionan las observaciones"
    )
    return out.sort_values("lead_band").reset_index(drop=True)


def metrics_by_segment(
    df: pd.DataFrame,
    segment_col: str = "market_segment",
    actual_col: str = "actual",
    forecast_col: str = "forecast",
    min_obs: int = 20,
) -> pd.DataFrame:
    """Precisión por segmento de mercado con guarda de volumen.

    Un segmento con menos de ``min_obs`` observaciones válidas no publica su
    métrica individual: se marca ``excluded_by_volume`` y se lee en el grupo
    ``Otros``. Nunca se inventa una métrica estable con pocas noches.
    """
    if df.empty or segment_col not in df.columns:
        return pd.DataFrame()
    work = df.copy()
    work[segment_col] = work[segment_col].astype("string").fillna("Sin segmento")
    out = _metrics_by(work, [segment_col], actual_col, forecast_col)
    if out.empty:
        return out
    small = pd.to_numeric(out["n_obs"], errors="coerce").fillna(0) < int(min_obs)
    out["excluded_by_volume"] = small
    out["read_group"] = np.where(small, "Otros", out[segment_col])
    return out.sort_values("wmape").reset_index(drop=True)

def metrics_by_property(
    df: pd.DataFrame,
    property_col: str = "property",
    actual_col: str = "actual",
    forecast_col: str = "forecast",
) -> pd.DataFrame:
    """6.5 — Tabla por propiedad + ranking de precisión.

    Incluye el contexto de escala de los reales (media y P10): el MAPE
    diario con reales de pocas noches infla el error aparente de
    propiedades chicas — un real de 4 RN convierte ±5 RN en '+125%'.
    """
    out = _metrics_by(df, [property_col], actual_col, forecast_col)
    ctx = (
        df.groupby(property_col, dropna=False, observed=True)[actual_col]
        .agg(mean_actual="mean", p10_actual=lambda s: s.quantile(0.10))
        .reset_index()
    )
    out = out.merge(ctx, on=property_col, how="left")
    out = out.sort_values("wmape").reset_index(drop=True)
    out["rank"] = np.arange(1, len(out) + 1)
    return out


def metrics_by_property_weekly(
    df: pd.DataFrame,
    property_col: str = "property",
    date_col: str = "stay_date",
    actual_col: str = "actual",
    forecast_col: str = "forecast",
) -> pd.DataFrame:
    """Precisión por propiedad al grano SEMANAL (suma antes de medir).

    Forecast y reales se suman por (propiedad, semana) y las métricas se
    miden sobre las semanas — el grano operativo de staffing/compras y el
    único honesto para propiedades chicas: el ruido diario de reales
    diminutos (una noche de 4 RN) se cancela al agregar y queda la señal
    de nivel. ``n_obs`` cuenta semanas, no días.
    """
    work = df.copy()
    dates = parse_dates_flexible(work[date_col])
    work["_week"] = dates.dt.to_period("W-SUN")
    agg = (
        work.dropna(subset=["_week"])
        .groupby([property_col, "_week"], dropna=True, observed=True)
        .agg(**{actual_col: (actual_col, "sum"), forecast_col: (forecast_col, "sum")})
        .reset_index()
    )
    if agg.empty:
        return pd.DataFrame(
            columns=[
                property_col,
                "mape",
                "wmape",
                "mae",
                "rmse",
                "bias",
                "n_obs",
                "n_mape_excluded",
            ]
        )
    out = _metrics_by(agg, [property_col], actual_col, forecast_col)
    return out.sort_values("wmape").reset_index(drop=True)


def property_ranking(table: pd.DataFrame) -> dict:
    """Mejores/peores propiedades y volatilidad del error."""
    if table.empty:
        return {}
    sorted_t = table.sort_values("wmape")
    return {
        "best": sorted_t.iloc[0]["property"],
        "worst": sorted_t.iloc[-1]["property"],
        "error_volatility": float(table["wmape"].std()) if len(table) > 1 else 0.0,
        "worst_bias": float(table.loc[table["wmape"].idxmax(), "bias"]),
    }


def metrics_by_seasonality(
    df: pd.DataFrame,
    date_col: str = "stay_date",
    actual_col: str = "actual",
    forecast_col: str = "forecast",
) -> dict[str, pd.DataFrame]:
    """6.5 — Desgloses: mes, día de semana, weekend/weekday, temporada."""
    work = df.copy()
    dates = parse_dates_flexible(work[date_col])
    work["_month"] = dates.dt.month
    work["_dow"] = dates.dt.day_of_week
    work["_weekend"] = np.where(work["_dow"] >= 5, "weekend", "weekday")
    work["_season"] = pd.Categorical(
        dates.dt.month.map(SEASON_MAP),
        categories=["high", "shoulder", "low"],
        ordered=True,
    )
    return {
        "month": _metrics_by(work, ["_month"], actual_col, forecast_col).rename(
            columns={"_month": "month"}
        ),
        "day_of_week": _metrics_by(work, ["_dow"], actual_col, forecast_col).rename(
            columns={"_dow": "day_of_week"}
        ),
        "weekend_weekday": _metrics_by(
            work, ["_weekend"], actual_col, forecast_col
        ).rename(columns={"_weekend": "day_type"}),
        "season": _metrics_by(work, ["_season"], actual_col, forecast_col).rename(
            columns={"_season": "season"}
        ),
    }


def systematic_pattern(
    breakdown: pd.DataFrame,
    group_col: str,
    bias_threshold: float = 0.05,
    min_obs: int = 10,
) -> list[str]:
    """6.5 — Insights accionables: patrones de fallo sistemático detectados.

    Ejemplo: 'Weekend demand is consistently under-forecast by 12%.'
    """
    insights: list[str] = []
    if "n_obs" in breakdown.columns:
        breakdown = breakdown.loc[breakdown["n_obs"] >= min_obs]
    for _, row in breakdown.iterrows():
        bias = row.get("bias", np.nan)
        if not np.isfinite(bias) or abs(bias) < bias_threshold:
            continue
        direction = "sub-pronostica" if bias < 0 else "sobre-pronostica"
        group = row[group_col]
        insights.append(
            f"Grupo '{group}': {direction} sistemáticamente {abs(bias):.1%} "
            f"(bias={bias:+.3f}, n={int(row['n_obs'])})"
        )
    return insights
