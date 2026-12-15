"""Features por segmento de mercado y de ADR (cambio add-segment-revenue-forecast).

Todas las features se calculan en orden temporal y solo con historia anterior
a la fila: el mix usa medias rolling hacia atrás (excluyendo la fila propia),
los lags del segmento se alinean a calendario y el ADR nunca divide por cero
(RN = 0 ⇒ ADR nulo, jamás infinito).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.data.dates import parse_dates_flexible
from src.features.asof import rolling_backward
from src.features.demand import add_demand_features
from src.features.pickup import add_pickup_features

MIN_SEGMENT_OBS = 30


def add_segment_mix_features(
    df: pd.DataFrame,
    date_col: str = "stay_date",
    value_col: str = "room_nights",
    segment_col: str = "market_segment",
    group_col: str = "property",
    window_days: int = 28,
) -> pd.DataFrame:
    """Participación del segmento en RN y su media rolling as-of.

    ``segment_rn_share`` es la participación del día y
    ``segment_share_ma_<w>`` la media de la ventana ANTERIOR (la fila propia
    nunca entra). Para fechas sin observación se arrastra el último valor
    conocido, que es legal as-of.
    """
    out = df.copy()
    out[date_col] = parse_dates_flexible(out[date_col])
    out = out.loc[out[date_col].notna()].copy()
    vals = pd.to_numeric(out[value_col], errors="coerce")
    total = vals.groupby([out[group_col], out[date_col]]).transform("sum")
    out["segment_rn_share"] = vals / total.replace(0, np.nan)
    full = pd.date_range(out[date_col].min(), out[date_col].max(), freq="D")
    col = f"segment_share_ma_{window_days}"
    out[col] = np.nan
    for _, g in out.groupby([group_col, segment_col], sort=False):
        daily = g.groupby(date_col)["segment_rn_share"].mean().sort_index()
        daily = daily.reindex(full)
        roll = rolling_backward(daily, window_days, "mean").ffill()
        dates = pd.DatetimeIndex(g[date_col])
        out.loc[g.index, col] = roll.reindex(dates).to_numpy(dtype=float)
    return out


def add_segment_features(
    df: pd.DataFrame,
    date_col: str = "stay_date",
    value_col: str = "room_nights",
    segment_col: str = "market_segment",
    group_col: str = "property",
    min_obs: int = MIN_SEGMENT_OBS,
) -> tuple[pd.DataFrame, dict[str, list[str]]]:
    """Lags/rolling por segmento con fallback declarado al nivel propiedad.

    Un segmento que aún no acumula ``min_obs`` observaciones propias usa las
    features de la propiedad; el fallback se registra por feature y por
    ``PROPIEDAD | SEGMENTO`` (nunca en silencio).
    """
    out = df.copy()
    key = "_segment_key"
    out[key] = out[group_col].astype(str) + " | " + out[segment_col].astype(str)
    seg_feats, _ = add_demand_features(
        out, date_col=date_col, value_col=value_col, group_col=key
    )
    prop_feats, _ = add_demand_features(
        out, date_col=date_col, value_col=value_col, group_col=group_col
    )
    feature_cols = [
        c for c in seg_feats.columns if c.startswith(("lag_", "rolling_", "same_"))
    ]
    ordered = out.sort_values([key, date_col])
    cum_obs = ordered.groupby(key).cumcount().reindex(out.index)
    result = out.drop(columns=[key])
    fallbacks: dict[str, list[str]] = {}
    for col in feature_cols:
        seg_vals = seg_feats[col].reindex(out.index).copy()
        prop_vals = prop_feats[col].reindex(out.index)
        mask = seg_vals.isna() & prop_vals.notna() & (cum_obs < min_obs)
        if bool(mask.any()):
            seg_vals.loc[mask] = prop_vals.loc[mask]
            fallbacks[col] = sorted(
                {
                    f"{out.loc[i, group_col]} | {out.loc[i, segment_col]}"
                    for i in out.index[mask]
                }
            )
        result[col] = seg_vals
    return result, fallbacks


def add_adr_features(
    df: pd.DataFrame,
    date_col: str = "stay_date",
    revenue_col: str = "room_revenue",
    rn_col: str = "room_nights",
    group_cols: tuple[str, ...] = ("property",),
    lags: tuple[int, ...] = (1, 7, 14, 28),
    rolling_windows: tuple[int, ...] = (7, 14, 28),
) -> pd.DataFrame:
    """ADR = revenue / RN (nulo si RN = 0) y sus lags/rolling por grupo.

    El ADR se agrega sumando revenue y RN antes de dividir (nunca promedio de
    ADRs). Los lags se alinean a calendario: un día sin ADR es NaN y no
    desplaza la semántica temporal; los rolling lo saltan con min_periods.
    """
    out = df.copy()
    out[date_col] = parse_dates_flexible(out[date_col])
    out = out.loc[out[date_col].notna()].copy()
    out["adr"] = np.nan
    keys = list(group_cols)
    for _, g in out.groupby(keys, sort=False, dropna=False):
        daily_rn = g.groupby(date_col)[rn_col].sum(min_count=1)
        daily_rev = g.groupby(date_col)[revenue_col].sum(min_count=1)
        adr = (daily_rev / daily_rn.where(daily_rn > 0)).replace(
            [np.inf, -np.inf], np.nan
        )
        adr = adr.dropna().sort_index()
        if adr.empty:
            continue
        grid = pd.date_range(adr.index.min(), adr.index.max(), freq="D")
        adr = adr.reindex(grid)
        feats: dict[str, pd.Series] = {}
        for k in lags:
            feats[f"adr_lag_{k}"] = adr.shift(k)
        for w in rolling_windows:
            feats[f"adr_rolling_mean_{w}"] = rolling_backward(adr, w, "mean")
        dates = pd.DatetimeIndex(g[date_col])
        out.loc[g.index, "adr"] = adr.reindex(dates).to_numpy(dtype=float)
        for name, s in feats.items():
            out.loc[g.index, name] = s.reindex(dates).to_numpy(dtype=float)
    return out


def add_segment_pickup_features(
    pickup_df: pd.DataFrame,
    segment_col: str = "market_segment",
    property_col: str = "property",
    cutoff: pd.Timestamp | None = None,
    **kwargs,
) -> pd.DataFrame:
    """Features de pickup por (propiedad, segmento).

    Sin columna de segmento devuelve exactamente el pickup actual (una sola
    población), de modo que una fuente vieja sigue funcionando.
    """
    extra = (segment_col,) if segment_col in pickup_df.columns else ()
    return add_pickup_features(
        pickup_df,
        group_col=property_col,
        extra_group_cols=extra,
        cutoff=cutoff,
        **kwargs,
    )
def add_revenue_mix_features(
    df: pd.DataFrame,
    date_col: str = "stay_date",
    revenue_col: str = "room_revenue",
    property_col: str = "property",
    dimension_col: str = "market_segment",
    window_days: int = 28,
    prefix: str = "rev",
) -> pd.DataFrame:
    """Participación de una dimensión en el revenue con media rolling as-of.

    ``<prefix>_share`` es la participación del día y
    ``<prefix>_share_ma_<w>`` la media de la ventana ANTERIOR (la fila propia
    nunca entra). La dimensión puede ser segmento o ratecode/tipo de
    habitación. Sin la columna de dimensión se devuelve el frame intacto con
    la omisión documentada por el caller.
    """
    out = df.copy()
    if dimension_col not in out.columns:
        return out
    out[date_col] = parse_dates_flexible(out[date_col])
    out = out.loc[out[date_col].notna()].copy()
    values = pd.to_numeric(out[revenue_col], errors="coerce")
    total = values.groupby([out[property_col], out[date_col]]).transform("sum")
    out[f"{prefix}_share"] = values / total.replace(0, np.nan)
    col = f"{prefix}_share_ma_{window_days}"
    out[col] = np.nan
    full = pd.date_range(out[date_col].min(), out[date_col].max(), freq="D")
    for _, g in out.groupby([property_col, dimension_col], sort=False, dropna=False):
        daily = g.groupby(date_col)[f"{prefix}_share"].mean().sort_index()
        daily = daily.reindex(full)
        roll = rolling_backward(daily, window_days, "mean").ffill()
        dates = pd.DatetimeIndex(g[date_col])
        out.loc[g.index, col] = roll.reindex(dates).to_numpy(dtype=float)
    return out


def add_rate_mix_features(
    df: pd.DataFrame,
    date_col: str = "stay_date",
    revenue_col: str = "room_revenue",
    rn_col: str = "room_nights",
    property_col: str = "property",
    rate_col: str = "rate",
    window_days: int = 28,
) -> tuple[pd.DataFrame, dict]:
    """Features de mezcla tarifaria; omisión atribuida si no hay fuente.

    Devuelve el frame con la participación de cada ratecode en revenue y RN,
    y un dict ``missing_features`` con las propiedades sin tarifa declarada
    (nunca una omisión global silenciosa).
    """
    missing: dict[str, list[str]] = {}
    if rate_col not in df.columns:
        props = sorted(str(p) for p in df[property_col].dropna().unique())
        missing["rate_mix"] = props
        return df.copy(), missing
    out = add_revenue_mix_features(
        df, date_col, revenue_col, property_col, rate_col, window_days, prefix="rate"
    )
    # participación en RN por tarifa, con la misma semántica as-of
    out["rate_rn_share"] = np.nan
    values = pd.to_numeric(out[rn_col], errors="coerce")
    total = values.groupby([out[property_col], out[date_col]]).transform("sum")
    out["rate_rn_share"] = values / total.replace(0, np.nan)
    return out, missing

