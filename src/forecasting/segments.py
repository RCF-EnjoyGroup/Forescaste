"""Capa de segmentos del forecast (cambio add-segment-revenue-forecast).

Responsabilidades:
- catálogo y elegibilidad de segmentos (guarda de volumen),
- política de segmentos desconocidos (Otros o exclusión),
- mix histórico as-of para los segmentos sin modelo propio,
- reconciliación del vector de segmentos al total publicado de la
  propiedad: la suma SIEMPRE iguala al total y la brecha del ajuste se
  reporta (nunca se ajusta en silencio).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

ALL_SEGMENT = "ALL"
OTHERS_SEGMENT = "Otros"
TOTAL_SEGMENTS = {ALL_SEGMENT, "TOTAL"}


def segment_catalog(df: pd.DataFrame, segment_col: str = "market_segment") -> dict[str, int]:
    """Conteo de filas por segmento (catálogo usado por la corrida)."""
    if segment_col not in df.columns:
        return {ALL_SEGMENT: int(len(df))}
    counts = df[segment_col].dropna().astype(str).value_counts()
    return {str(k): int(v) for k, v in counts.items()}


def eligible_segments(
    df: pd.DataFrame,
    segment_col: str = "market_segment",
    value_col: str = "room_nights",
    min_obs: int = 30,
    min_rn: int = 100,
) -> list[str]:
    """Segmentos con evidencia suficiente para selección propia.

    El volumen se mide sobre la historia as-of: un segmento con pocas
    observaciones o pocas Room Nights opera con el campeón de la propiedad
    y reparto por mix (fallback declarado), no con folds inestables.
    """
    if segment_col not in df.columns:
        return []
    work = df.dropna(subset=[segment_col])
    if work.empty:
        return []
    stats = work.groupby(work[segment_col].astype(str))[value_col].agg(["count", "sum"])
    ok = (stats["count"] >= min_obs) & (stats["sum"] >= min_rn)
    return sorted(str(s) for s in stats.index[ok])


def apply_unknown_policy(
    df: pd.DataFrame,
    known: set[str],
    policy: str = "others",
    segment_col: str = "market_segment",
) -> tuple[pd.DataFrame, dict]:
    """Segmentos fuera del catálogo: a `Otros` o excluidos, nunca en silencio."""
    if segment_col not in df.columns:
        return df, {"unknown": [], "policy": policy}
    values = df[segment_col].astype(str)
    unknown = sorted(set(values.dropna()) - set(known) - {ALL_SEGMENT, OTHERS_SEGMENT})
    if not unknown:
        return df, {"unknown": [], "policy": policy}
    out = df.copy()
    mask = out[segment_col].astype(str).isin(unknown)
    if policy == "exclude":
        out = out.loc[~mask].copy()
    else:
        out.loc[mask, segment_col] = OTHERS_SEGMENT
    return out, {"unknown": unknown, "policy": policy}


def latest_mix(
    df: pd.DataFrame,
    cutoff: pd.Timestamp,
    segment_col: str = "market_segment",
    value_col: str = "room_nights",
    group_col: str = "property",
    date_col: str = "stay_date",
    window_days: int = 28,
) -> pd.DataFrame:
    """Mix histórico as-of por propiedad y segmento (última ventana).

    Devuelve columnas ``[property, market_segment, mix_share]``; propiedades
    sin historia quedan con el mix uniforme entre sus segmentos.
    """
    work = df.loc[pd.to_datetime(df[date_col]) <= pd.Timestamp(cutoff)].copy()
    work = work.dropna(subset=[segment_col, value_col])
    if work.empty:
        return pd.DataFrame(columns=[group_col, segment_col, "mix_share"])
    start = pd.Timestamp(cutoff) - pd.Timedelta(days=int(window_days))
    recent = work.loc[pd.to_datetime(work[date_col]) > start]
    if recent.empty:
        recent = work
    agg = (
        recent.groupby([group_col, segment_col], as_index=False)[value_col]
        .sum()
        .rename(columns={value_col: "mix_rn"})
    )
    total = agg.groupby(group_col)["mix_rn"].transform("sum")
    agg["mix_share"] = agg["mix_rn"] / total.replace(0, np.nan)
    # fallback uniforme para propiedades sin RN en la ventana
    empty = total.fillna(0) <= 0
    if bool(empty.any()):
        props = agg.loc[empty.reindex(agg.index).fillna(False), group_col]
        for prop in props.unique():
            mask = agg[group_col] == prop
            agg.loc[mask, "mix_share"] = 1.0 / int(mask.sum())
    return agg[[group_col, segment_col, "mix_share"]]


def mix_forecast(
    totals: pd.DataFrame,
    mix: pd.DataFrame,
    *,
    property_col: str = "property",
    date_col: str = "stay_date",
    total_col: str = "final_forecast_rn",
    segment_col: str = "market_segment",
) -> pd.DataFrame:
    """Reparte el total por el mix histórico (segmentos sin modelo propio)."""
    out = totals[[property_col, date_col, total_col]].merge(
        mix, on=property_col, how="left"
    )
    out["mix_share"] = out["mix_share"].fillna(0.0)
    out["segment_forecast_rn"] = out[total_col] * out["mix_share"]
    return out


def reconcile_segments(
    raw: pd.DataFrame,
    totals: pd.DataFrame,
    *,
    property_col: str = "property",
    date_col: str = "stay_date",
    segment_col: str = "market_segment",
    forecast_col: str = "segment_forecast_rn",
    booked_col: str = "current_booked_rn",
    total_col: str = "final_forecast_rn",
    clip: tuple[float, float] = (0.5, 2.0),
) -> tuple[pd.DataFrame, dict]:
    """Escala el vector de segmentos para que sume EXACTAMENTE al total.

    El total publicado manda (respeta capacidad y piso de la propiedad).
    El factor multiplicativo se acota con ``clip``; si el clip no alcanza,
    el residual se fuerza y se declara. El piso de reservas por segmento se
    respeta salvo que su suma exceda el total: ahí el total manda y el
    faltante se reporta.
    """
    out = raw.merge(
        totals[[property_col, date_col, total_col]],
        on=[property_col, date_col],
        how="left",
    )
    if out[total_col].isna().any():
        out[total_col] = out[total_col].fillna(
            out.groupby([property_col, date_col])[forecast_col].transform("sum")
        )
    frames: list[pd.DataFrame] = []
    gap_pre = 0.0
    n_clipped = 0
    floor_shortfall = 0.0
    n_forced = 0
    for _, g in out.groupby([property_col, date_col], sort=False):
        g = g.copy()
        total = max(float(g[total_col].iloc[0]), 0.0)
        vals = pd.to_numeric(g[forecast_col], errors="coerce").fillna(0).clip(lower=0)
        vals = vals.to_numpy(dtype=float)
        booked = (
            pd.to_numeric(g[booked_col], errors="coerce").fillna(0).clip(lower=0).to_numpy(dtype=float)
            if booked_col in g.columns
            else np.zeros(len(g), dtype=float)
        )
        s = float(vals.sum())
        gap_pre += total - s
        base = vals if s > 0 else (booked if booked.sum() > 0 else np.ones(len(g)))
        factor = total / base.sum() if base.sum() > 0 else 0.0
        if s > 0:
            clipped = float(np.clip(factor, clip[0], clip[1]))
            if not np.isclose(clipped, factor):
                n_clipped += 1
            factor = clipped
        alloc = base * factor
        residual = total - float(alloc.sum())
        if abs(residual) > 1e-9:
            n_forced += 1
            w = vals if vals.sum() > 0 else (booked if booked.sum() > 0 else np.ones(len(g)))
            alloc = alloc + residual * (w / w.sum())
        if booked.sum() > 0 and booked.sum() >= total:
            floor_shortfall += float(booked.sum() - total)
            alloc = total * booked / booked.sum()
        else:
            below = booked > alloc
            if bool(below.any()):
                need = float((booked[below] - alloc[below]).sum())
                donor = ~below
                if donor.any() and alloc[donor].sum() > 0 and need > 0:
                    alloc[donor] -= need * alloc[donor] / alloc[donor].sum()
                alloc[below] = booked[below]
        alloc = np.clip(alloc, 0.0, None)
        if alloc.sum() > 0 and abs(float(alloc.sum()) - total) > 1e-9:
            alloc = alloc * (total / float(alloc.sum()))
        g[forecast_col] = alloc
        g["segment_clip_factor"] = factor
        frames.append(g)
    result = pd.concat(frames) if frames else out
    report = {
        "gap_pre_reconciliation": float(gap_pre),
        "n_dates_clipped": int(n_clipped),
        "n_dates_forced_residual": int(n_forced),
        "floor_shortfall_total": float(floor_shortfall),
        "clip": [float(clip[0]), float(clip[1])],
    }
    return result, report

# --------------------------------------------------------------------------
# liberación de bloqueos por segmento (openspec segment-block-wash)
# --------------------------------------------------------------------------

WASH_BANDS = ((0, 14, "0-14"), (15, 30, "15-30"), (31, 60, "31-60"), (61, 10_000, "61+"))


def wash_band(lead: int) -> str:
    lead = int(lead)
    for lo, hi, name in WASH_BANDS:
        if lo <= lead <= hi:
            return name
    return WASH_BANDS[0][2]


def block_wash_factors(
    pickup: pd.DataFrame,
    actual: pd.DataFrame,
    cutoff: pd.Timestamp,
    segments: list[str],
    *,
    window_days: int = 365,
    shrinkage: float = 30.0,
    clip: tuple[float, float] = (0.5, 1.0),
    segment_col: str = "market_segment",
) -> dict[tuple[str, str, str], float]:
    """r = Σ real / Σ on the books por (propiedad, segmento, banda de lead).

    As-of: solo snapshots ≤ corte de estancias ya ocurridas en los
    ``window_days`` previos al corte. Encogido hacia 1.0 con
    ``n/(n+shrinkage)`` (n = estancias distintas de la celda) y acotado.
    """
    c = pd.Timestamp(cutoff)
    if pickup is None or pickup.empty or not segments:
        return {}
    p = pickup.loc[
        pickup[segment_col].astype(str).isin([str(s) for s in segments])
        & (pd.to_datetime(pickup["snapshot_date"]) <= c)
        & (pd.to_datetime(pickup["stay_date"]) <= c)
        & (pd.to_datetime(pickup["stay_date"]) > c - pd.Timedelta(days=int(window_days)))
    ]
    if p.empty:
        return {}
    act = actual.loc[pd.to_datetime(actual["stay_date"]) <= c]
    act = act.groupby(["property", "stay_date", segment_col], as_index=False)["room_nights"].sum()
    m = p.merge(act, on=["property", "stay_date", segment_col], how="left")
    m["room_nights"] = m["room_nights"].fillna(0.0)
    m = m.loc[m["pickup_rn"] > 0]
    if m.empty:
        return {}
    m["band"] = m["lead_days"].map(wash_band)
    out: dict[tuple[str, str, str], float] = {}
    for (prop, seg, band), g in m.groupby(["property", segment_col, "band"]):
        otb = float(g["pickup_rn"].sum())
        if otb <= 0:
            continue
        r = float(g["room_nights"].sum()) / otb
        n = float(g["stay_date"].nunique())
        w = n / (n + float(shrinkage))
        r = 1.0 + w * (r - 1.0)
        out[(str(prop), str(seg), str(band))] = float(np.clip(r, clip[0], clip[1]))
    return out
