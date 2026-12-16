"""Ventana de temporada alta en la puerta de RR/ADR (openspec adr-gate-high-season).

El WMAPE global de ADR esconde el pico de fin de año: la condición mide el
ADR del modelo operativo en los folds de ADR dentro de las ventanas de
feriado clave y bloquea solo si el horizonte publicado contiene temporada
alta.
"""

import pandas as pd
import pytest

from src.config import load_config
from src.features.holidays import build_holiday_calendar
from src.forecasting.runner import _apply_high_season, _high_season_adr_check

CAL = build_holiday_calendar(range(2024, 2028), ("CR", "US"), 4)
DIC = pd.date_range("2025-12-21", "2026-01-05", freq="D")  # dentro de fin_de_ano
MAYO = pd.date_range("2026-05-10", "2026-05-20", freq="D")  # sin feriado clave
HZ_DIC = pd.Series(pd.date_range("2026-12-17", "2027-01-10", freq="D"))
HZ_FEB = pd.Series(pd.date_range("2027-02-01", "2027-02-20", freq="D"))
OP = {"A": "adr_ly_trend", "B": "ets"}


def _preds(err: float, dates=DIC, props=("A", "B"), model_for=OP) -> pd.DataFrame:
    rows = []
    for p in props:
        for d in dates:
            # fila del modelo operativo con el error dado + otra de un modelo
            # no operativo con error enorme (no debe contar)
            rows.append({"property": p, "model": model_for[p], "fold": 1,
                         "stay_date": d, "actual": 100.0, "forecast": 100.0 * (1 + err)})
            rows.append({"property": p, "model": "seasonal_naive", "fold": 1,
                         "stay_date": d, "actual": 100.0, "forecast": 300.0})
    return pd.DataFrame(rows)


def _check(preds, hz=HZ_DIC, cfg=None):
    return _high_season_adr_check(preds, OP, CAL, hz, cfg)


def test_bajo_umbral_pasa_y_solo_cuenta_el_modelo_operativo():
    hs = _check(_preds(-0.20))
    assert hs["applies"] is True
    assert hs["wmape"] == pytest.approx(0.20)
    assert hs["bias"] == pytest.approx(-0.20)
    assert hs["n_obs"] == 2 * len(DIC)
    assert hs["reasons"] == []
    assert {r["key"] for r in hs["by_key"]} == {"fin_de_ano"}
    assert {r["property"] for r in hs["by_property"]} == {"A", "B"}


def test_sobre_umbral_falla_con_motivo():
    hs = _check(_preds(-0.35))
    assert hs["reasons"] == ["WMAPE ADR temporada alta 0.350 >= 0.300"]
    gate = {"passed": True, "reasons": [], "override_reason": None}
    _apply_high_season(gate, hs)
    assert gate["passed"] is False
    assert gate["high_season"] is hs


def test_no_evaluable_falla_si_aplica():
    hs = _check(_preds(-0.10, dates=MAYO))  # folds sin fechas de temporada alta
    assert hs["n_obs"] == 0
    assert "temporada alta no evaluable" in hs["reasons"][0]


def test_horizonte_sin_temporada_alta_no_bloquea():
    hs = _check(_preds(-0.50), hz=HZ_FEB)
    assert hs["applies"] is False
    assert hs["wmape"] == pytest.approx(0.50)  # se reporta igual
    assert hs["reasons"] == []


def test_knob_apagado_no_toca_la_puerta():
    hs = _check(_preds(-0.50), cfg={"enabled": False})
    gate = {"passed": True, "reasons": []}
    _apply_high_season(gate, hs)
    assert gate["passed"] is True and gate["reasons"] == []
    assert hs["enabled"] is False


def test_override_vigente_queda_declarado():
    hs = _check(_preds(-0.40))
    gate = {"passed": True, "reasons": [], "override_reason": "excepción 2026-12"}
    _apply_high_season(gate, hs)
    assert gate["passed"] is False and gate["override_applied"] is True


def test_config_defaults():
    hs = load_config().adr["high_season"]
    assert hs == {
        "enabled": True, "keys": ["fin_de_ano", "semana_santa"],
        "adr_wmape": 0.30, "min_obs": 30, "only_when_in_horizon": True,
    }
