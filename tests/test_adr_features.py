"""Features de ADR y mix tarifario (tasks 2.1-2.3)."""

import numpy as np
import pandas as pd
import pytest

from src.features.segments import (
    add_adr_features,
    add_rate_mix_features,
    add_revenue_mix_features,
)


def _segment_adr(n=120, start="2026-01-01"):
    dates = pd.date_range(start, periods=n, freq="D")
    rows = []
    for i, d in enumerate(dates):
        for seg, share, adr in (("Transient", 0.6, 120.0), ("Group", 0.4, 80.0)):
            rn = 50 + i % 7
            rn_seg = round(rn * share)
            rows.append(
                {
                    "property": "A",
                    "stay_date": d,
                    "market_segment": seg,
                    "room_nights": rn_seg,
                    "room_revenue": rn_seg * adr,
                }
            )
    return pd.DataFrame(rows)


def test_adr_por_segmento_y_rolling_excluye_fila_propia():
    df = _segment_adr()
    out = add_adr_features(
        df, group_cols=("property", "market_segment"),
        lags=(1,), rolling_windows=(7,),
    )
    transient = out[out.market_segment == "Transient"].sort_values("stay_date").reset_index(drop=True)
    assert transient["adr_lag_1"].iloc[40] == pytest.approx(
        transient["adr"].iloc[39]
    )
    manual = transient["adr"].iloc[33:40].mean()
    assert transient["adr_rolling_mean_7"].iloc[40] == pytest.approx(manual)


def test_adr_nulo_con_rn_cero_sin_desplazar_lags():
    df = pd.DataFrame(
        {
            "property": ["A"] * 4,
            "stay_date": pd.to_datetime(
                ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"]
            ),
            "room_nights": [10, 0, 20, 5],
            "room_revenue": [1000.0, 0.0, 3000.0, 500.0],
        }
    )
    out = add_adr_features(df, lags=(1, 2), rolling_windows=(7,))
    assert pd.isna(out["adr"].iloc[1])
    assert not np.isinf(out["adr"]).any()
    assert pd.isna(out["adr_lag_1"].iloc[2])  # el 2-ene no tiene ADR
    assert pd.isna(out["adr_lag_2"].iloc[3])  # lag 2 del 4-ene cae en el 2-ene
    assert out["adr_lag_1"].iloc[3] == pytest.approx(150.0)  # 3-ene


def test_mix_de_revenue_por_segmento_suma_uno_y_rolling():
    df = _segment_adr()
    out = add_revenue_mix_features(df, window_days=3, prefix="segment")
    total = out.groupby("stay_date")["segment_share"].sum()
    assert np.allclose(total.to_numpy(), 1.0)
    sub = out[out.market_segment == "Transient"].sort_values("stay_date").reset_index(drop=True)
    manual = sub["segment_share"].iloc[1:4].mean()
    assert sub["segment_share_ma_3"].iloc[4] == pytest.approx(manual)


def test_rate_mix_sin_fuente_se_declara_y_con_fuente_calcula():
    df = _segment_adr(n=30)
    out, missing = add_rate_mix_features(df)
    assert missing["rate_mix"] == ["A"]
    assert "rate_share" not in out.columns

    with_rate = df.copy()
    with_rate["rate"] = np.where(with_rate.market_segment == "Transient", "BAR", "GROUP")
    out2, missing2 = add_rate_mix_features(with_rate)
    assert missing2 == {}
    assert out2["rate_share"].notna().any()
    assert out2["rate_rn_share"].notna().any()