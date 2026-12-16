"""Mezcla de tarifas en temporada alta (openspec adr-high-season-mix)."""

import numpy as np
import pandas as pd

from src.config import load_config
from src.features.holidays import build_holiday_calendar
from src.forecasting.adr_model import build_adr_forecast

CAL = build_holiday_calendar(range(2023, 2027), ("CR",), 4)
CUT = pd.Timestamp("2025-12-01")
H = 45  # cubre fin de año


def _data():
    dates = pd.date_range("2023-06-01", CUT, freq="D")
    peak = np.array([CAL.window_key(d) == "fin_de_ano" for d in dates])
    rows = []
    for d, pk in zip(dates, peak):
        # tarifa barata domina fuera del pico; en el pico domina la cara
        rows.append({"property": "P", "stay_date": d, "ratecode": "BAR",
                     "rooms_sold": 5 if pk else 40, "room_revenue": (5 if pk else 40) * 100.0})
        rows.append({"property": "P", "stay_date": d, "ratecode": "PEAK",
                     "rooms_sold": 40 if pk else 5, "room_revenue": (40 if pk else 5) * 300.0})
    rm = pd.DataFrame(rows)
    agg = rm.groupby(["property", "stay_date"], as_index=False)[["rooms_sold", "room_revenue"]].sum()
    adr = pd.DataFrame({"property": "P", "stay_date": agg["stay_date"],
                        "room_nights": agg["room_revenue"] / agg["rooms_sold"]})
    pick = pd.DataFrame(columns=["property", "stay_date", "snapshot_date", "lead_days", "pickup_rn"])
    return adr, pick, rm


def _run(mode, model="seasonal_naive"):
    adr, pick, rm = _data()
    out, rep = build_adr_forecast(
        adr, pick, rm, CUT, H, {}, CAL, model_by_property={"P": model},
        high_season_keys=["fin_de_ano", "semana_santa"], high_season_mode=mode,
    )
    return out.set_index("stay_date")["adr_forecast"], rep


def test_default_bit_a_bit_y_solo_cambian_fechas_de_temporada_alta():
    base, rep0 = _run(None)
    adr, pick, rm = _data()
    legacy, _ = build_adr_forecast(adr, pick, rm, CUT, H, {}, CAL, model_by_property="seasonal_naive")
    assert np.allclose(base.to_numpy(), legacy.set_index("stay_date")["adr_forecast"].to_numpy())
    assert rep0["high_season"]["mode"] is None
    prop, rep = _run("property")
    hs = np.array([CAL.window_key(d) in {"fin_de_ano", "semana_santa"} for d in prop.index])
    assert hs.any() and (~hs).any()
    assert np.allclose(prop[~hs].to_numpy(), base[~hs].to_numpy())
    assert rep["high_season"]["properties"]["P"] == "property_series"


def test_property_captura_el_pico_que_la_mezcla_reciente_aplana():
    # con un modelo que ve el calendario (año previo alineado)
    base, _ = _run(None, "adr_ly_trend")
    prop, _ = _run("property", "adr_ly_trend")
    hs = np.array([CAL.window_key(d) == "fin_de_ano" for d in prop.index])
    # ADR del pico ~ (5*100 + 40*300)/45 ≈ 278; la mezcla reciente ≈ 122
    assert prop[hs].mean() > base[hs].mean() + 100


def test_config_default():
    assert load_config().adr["high_season_mix"] == "property"
