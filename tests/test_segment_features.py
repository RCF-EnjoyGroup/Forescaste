"""Tests de features por segmento y ADR (tasks 2.1-2.3)."""

import numpy as np
import pandas as pd
import pytest

from src.features.segments import (
    add_adr_features,
    add_segment_features,
    add_segment_mix_features,
    add_segment_pickup_features,
)


def _segment_df(n=120, start="2026-01-01") -> pd.DataFrame:
    dates = pd.date_range(start, periods=n, freq="D")
    rows = []
    for i, d in enumerate(dates):
        rn = 100 + i % 7
        rows.append(
            {"property": "A", "stay_date": d, "market_segment": "Big",
             "room_nights": rn, "room_revenue": rn * 50.0}
        )
        rows.append(
            {"property": "A", "stay_date": d, "market_segment": "Tiny",
             "room_nights": 2, "room_revenue": 200.0}
        )
    return pd.DataFrame(rows)


def test_mix_suma_uno_y_rolling_excluye_fila_propia():
    df = _segment_df()
    out = add_segment_mix_features(df, window_days=3)
    per_date = out.groupby("stay_date")["segment_rn_share"].sum()
    assert np.allclose(per_date.to_numpy(), 1.0)
    big = out[out["market_segment"] == "Big"].sort_values("stay_date").reset_index(drop=True)
    manual = big["segment_rn_share"].iloc[1:4].mean()  # ventana anterior a la fecha 4
    assert big["segment_share_ma_3"].iloc[4] == pytest.approx(manual)


def test_mix_en_fecha_futura_arrastra_ultimo_conocido():
    df = _segment_df()
    future = pd.DataFrame(
        [{"property": "A", "stay_date": pd.Timestamp("2027-06-01"),
          "market_segment": "Big", "room_nights": np.nan, "room_revenue": np.nan}]
    )
    out = add_segment_mix_features(pd.concat([df, future], ignore_index=True), window_days=7)
    row = out[out["stay_date"] == pd.Timestamp("2027-06-01")]
    assert row["segment_share_ma_7"].notna().all()


def test_segmento_chico_cae_a_features_de_propiedad_y_se_declara():
    df = _segment_df()
    # el segmento Tiny aparece tarde y solo 6 días: historia insuficiente
    # mientras la propiedad ya tiene historia para prestarle sus features
    tiny = df["market_segment"] == "Tiny"
    df = pd.concat([df[~tiny], df.loc[tiny].iloc[40:46]]).reset_index(drop=True)
    out, fallbacks = add_segment_features(df, min_obs=30)
    assert "_segment_key" not in out.columns
    assert "A | Tiny" in fallbacks.get("rolling_mean_7", [])
    big = out[out["market_segment"] == "Big"].sort_values("stay_date").reset_index(drop=True)
    assert big["lag_1"].iloc[40] == pytest.approx(big["room_nights"].iloc[39])


def test_adr_nulo_con_rn_cero_y_sin_infinitos():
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
    out = add_adr_features(df)
    assert out["adr"].iloc[0] == pytest.approx(100.0)
    assert pd.isna(out["adr"].iloc[1])
    assert not np.isinf(out["adr"]).any()
    # el lag es calendario: el día sin ADR queda NaN, no salta al anterior
    assert pd.isna(out["adr_lag_1"].iloc[2])
    # el rolling salta el día sin ADR
    assert out["adr_rolling_mean_7"].iloc[3] == pytest.approx(125.0)


def test_pickup_por_segmento_no_mezcla_poblaciones():
    pick = pd.DataFrame(
        {
            "property": ["A"] * 4,
            "stay_date": pd.to_datetime(["2026-03-01"] * 4),
            "snapshot_date": pd.to_datetime(
                ["2026-01-01", "2026-01-02", "2026-01-01", "2026-01-02"]
            ),
            "lead_days": [59, 58, 59, 58],
            "pickup_rn": [10, 15, 20, 25],
            "market_segment": ["T", "T", "G", "G"],
        }
    )
    out = add_segment_pickup_features(pick, cutoff=pd.Timestamp("2026-01-02"))
    assert {"pickup_last_1d", "pickup_hist_mean_same_lead"} <= set(out.columns)
    t = out[(out["market_segment"] == "T") & (out["lead_days"] == 58)]
    g = out[(out["market_segment"] == "G") & (out["lead_days"] == 58)]
    assert t["pickup_hist_mean_same_lead"].iloc[0] == pytest.approx(15.0)
    assert g["pickup_hist_mean_same_lead"].iloc[0] == pytest.approx(25.0)


def test_pickup_sin_segmento_es_retrocompatible():
    pick = pd.DataFrame(
        {
            "property": ["A"] * 2,
            "stay_date": pd.to_datetime(["2026-03-01"] * 2),
            "snapshot_date": pd.to_datetime(["2026-01-01", "2026-01-02"]),
            "lead_days": [59, 58],
            "pickup_rn": [10, 15],
        }
    )
    out = add_segment_pickup_features(pick)
    assert "pickup_last_1d" in out.columns