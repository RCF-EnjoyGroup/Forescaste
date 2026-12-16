"""Almacén consolidado para Power BI (openspec powerbi-consolidated-store)."""

import pandas as pd
import pytest

from src.config import load_config
from src.features.holidays import build_holiday_calendar
from src.reporting.powerbi_store import update_powerbi_store

CUT = pd.Timestamp("2026-12-01")
DATES = pd.date_range("2026-12-02", periods=5, freq="D")


def _fc(segments=True, scale=1.0, revenue=True):
    rows = []
    for p in ("A", "B"):
        for d in DATES:
            lead = (d - CUT).days
            rows.append({"property": p, "stay_date": d, "market_segment": "ALL",
                         "lead_days": lead, "current_booked_rn": 30.0,
                         "final_forecast_rn": 50.0 * scale, "p10_forecast": 40.0,
                         "p90_forecast": 60.0, "expected_pickup_rn": 20.0 * scale,
                         "final_forecast_revenue": 5000.0 * scale if revenue else None,
                         "adr_forecast": 100.0 if revenue else None,
                         "model_name": "pickup_curve"})
            if segments:
                for seg, share in (("Transient", 0.6), ("Group", 0.4)):
                    rows.append({"property": p, "stay_date": d, "market_segment": seg,
                                 "lead_days": lead, "current_booked_rn": 30.0 * share,
                                 "final_forecast_rn": 50.0 * scale * share,
                                 "final_forecast_revenue": (5000.0 * scale * share) if revenue else None,
                                 "model_name": "pickup_curve"})
    return pd.DataFrame(rows)


def _real():
    rows = []
    for p in ("A", "B"):
        for d in pd.date_range("2026-11-01", "2026-12-01", freq="D"):
            for seg in ("Transient", "Group", "Wholesale"):
                rows.append({"property": p, "stay_date": d, "market_segment": seg,
                             "room_nights": 10, "room_revenue": 1000.0})
    return pd.DataFrame(rows)


def _cap():
    d = pd.date_range("2026-11-01", "2026-12-31", freq="D")
    return pd.concat([pd.DataFrame({"property": p, "stay_date": d, "capacity": 80}) for p in ("A", "B")])


def _run(tmp, run_id, mode="real", **kw):
    return update_powerbi_store(
        tmp, run_id=run_id, run_mode=mode, cutoff=CUT,
        forecast_table=kw.pop("fc", _fc()), actual_demand=_real(), capacity=_cap(),
        metrics={"wmape": 0.1, "mape": 12.0, "bias": -0.02, "mae": 3.0, "n_obs": 100},
        breakdowns={"property": pd.DataFrame({"property": ["A", "B"], "wmape": [0.1, 0.2], "n_obs": [50, 50]})},
        revenue_report={"adr_model_by_property": {"A": "adr_gbm", "B": "ets"},
                        "gate": {"adr_wmape": 0.18, "revenue_wmape": 0.16, "n_obs": 90,
                                 "high_season": {"wmape": 0.25, "bias": -0.2, "n_obs": 40,
                                                 "keys": ["fin_de_ano"]}}},
        model_by_property={"A": "pickup_curve", "B": "ets"},
        holiday_calendar=build_holiday_calendar(range(2025, 2028), ("CR",), 4),
        **kw,
    )


def test_sin_doble_conteo_y_suma_igual_al_total(tmp_path):
    paths = _run(tmp_path, "real-20261201-0800")
    f = pd.read_csv(paths["fact_forecast"])
    assert "ALL" not in set(f["market_segment"])
    assert "capacity" not in f.columns and "capacidad" not in f.columns
    assert f.groupby(["property", "stay_date"])["fc_rn"].sum().eq(50.0).all()
    assert f["otb_rn"].sum() == pytest.approx(30.0 * 10)
    assert f["fc_adr"].dropna().eq(100.0).all()  # ADR implícito por segmento
    assert set(f["modelo_adr"]) == {"adr_gbm", "ets"}


def test_upsert_idempotente_y_ultima_corrida_por_modo(tmp_path):
    _run(tmp_path, "real-20261201-0800")
    _run(tmp_path, "real-20261201-0800")  # misma corrida: reemplaza
    _run(tmp_path, "real-20261202-0800", fc=_fc(scale=2.0))
    paths = _run(tmp_path, "futuro-20261202-0900", mode="futuro")
    f = pd.read_csv(paths["fact_forecast"])
    assert f.groupby("run_id").size().eq(20).all()
    assert f["run_id"].nunique() == 3
    last = f.loc[f["ultima_corrida"]].groupby("modo")["run_id"].unique()
    assert list(last["real"]) == ["real-20261202-0800"]
    assert list(last["futuro"]) == ["futuro-20261202-0900"]
    p = pd.read_csv(paths["fact_precision"])
    assert p["run_id"].nunique() == 3
    assert set(p["target"]) == {"rn", "adr", "revenue"}
    assert "temporada_alta" in set(p["nivel"])


def test_sin_segmentos_fila_total(tmp_path):
    paths = _run(tmp_path, "real-20261201-0800", fc=_fc(segments=False))
    f = pd.read_csv(paths["fact_forecast"])
    assert set(f["market_segment"]) == {"Total"}
    assert len(f) == 10


def test_revenue_no_publicado_queda_vacio(tmp_path):
    paths = _run(tmp_path, "real-20261201-0800", fc=_fc(revenue=False))
    f = pd.read_csv(paths["fact_forecast"])
    assert f["fc_revenue"].isna().all() and f["fc_adr"].isna().all()
    assert not f["revenue_publicado"].any()


def test_real_separado_y_segmento_modelado(tmp_path):
    paths = _run(tmp_path, "real-20261201-0800")
    r = pd.read_csv(paths["fact_real"])
    assert {"real_rn", "real_revenue"} <= set(r.columns)
    assert not r.loc[r["market_segment"] == "Wholesale", "segmento_modelado"].any()
    assert r.loc[r["market_segment"] == "Transient", "segmento_modelado"].all()


def test_dimensiones_cubren_los_hechos(tmp_path):
    paths = _run(tmp_path, "real-20261201-0800")
    fechas = set(pd.read_csv(paths["dim_fecha"])["fecha"])
    for name, col in (("fact_forecast", "stay_date"), ("fact_real", "stay_date"),
                      ("fact_capacidad", "stay_date")):
        assert set(pd.read_csv(paths[name])[col]) <= fechas
    dim_f = pd.read_csv(paths["dim_fecha"]).set_index("fecha")
    assert bool(dim_f.loc["2026-12-05", "fin_de_semana"]) is True  # sábado
    assert {"es_feriado", "ventana_feriado"} <= set(dim_f.columns)
    dp = pd.read_csv(paths["dim_propiedad"]).set_index("property")
    assert dp.loc["A", "modelo_rn"] == "pickup_curve" and dp.loc["A", "modelo_adr"] == "adr_gbm"
    assert set(pd.read_csv(paths["dim_segmento"])["market_segment"]) == {"Transient", "Group", "Wholesale"}


def test_config_default():
    assert load_config().monitoring["powerbi_store_path"] == "outputs/powerbi"
