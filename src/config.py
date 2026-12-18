"""Configuración central del motor.

Carga ``config.yaml`` (raíz del proyecto) y permite sobreescribir valores por
variables de entorno (``FORECAST_HORIZON``, ``RETRAIN_FREQUENCY``,
``MIN_HISTORY``, ``RANDOM_SEED``) de modo que cambiar el horizonte u otra
política NO requiere tocar código (spec ``reporting`` / task 1.4).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"

_ENV_MAP = {
    "FORECAST_HORIZON": ("forecast_horizon", int),
    "RETRAIN_FREQUENCY": ("retrain_frequency", str),
    "MIN_HISTORY": ("min_history_days", int),
    "RANDOM_SEED": ("random_seed", int),
}


@dataclass(frozen=True)
class EngineConfig:
    """Vista inmutable de la configuración del motor."""

    random_seed: int
    forecast_horizon: int
    percentiles: tuple[int, ...]
    retrain_frequency: str
    min_history_days: int
    sources: dict[str, str]
    column_hints: dict[str, list[str]]
    property_aliases: dict[str, str] = field(default_factory=dict)
    excluded_properties: list[str] = field(default_factory=list)
    events_path: str = "data/events.csv"
    pickup_curve: dict[str, Any] = field(default_factory=dict)
    holidays: dict[str, Any] = field(default_factory=dict)
    benchmark: dict[str, Any] = field(default_factory=dict)
    monitoring: dict[str, Any] = field(default_factory=dict)
    segments: dict[str, Any] = field(default_factory=dict)
    revenue: dict[str, Any] = field(default_factory=dict)
    adr: dict[str, Any] = field(default_factory=dict)
    log_level: str = "INFO"
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def source_paths(self) -> dict[str, Path]:
        base = DEFAULT_CONFIG_PATH.parent
        return {k: (base / v if not Path(v).is_absolute() else Path(v)) for k, v in self.sources.items()}


def _coerce_env(value: str, kind: type) -> Any:
    return kind(value)


def load_config(path: str | Path | None = None, env: dict[str, str] | None = None) -> EngineConfig:
    """Carga la configuración desde YAML + overrides de entorno.

    Parameters
    ----------
    path:
        Ruta alternativa al ``config.yaml`` por defecto.
    env:
        Mapping de overrides estilo entorno (por defecto ``os.environ``);
        se inyecta en tests para no depender del entorno real.
    """
    cfg_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    with open(cfg_path, encoding="utf-8") as fh:
        data: dict[str, Any] = yaml.safe_load(fh) or {}

    env = os.environ if env is None else env
    forecast = dict(data.get("forecast") or {})
    retraining = dict(data.get("retraining") or {})

    values: dict[str, Any] = {
        "random_seed": int(data.get("random_seed", 42)),
        "forecast_horizon": int(forecast.get("horizon_days", 90)),
        "percentiles": tuple(int(p) for p in forecast.get("percentiles", [10, 50, 90])),
        "retrain_frequency": str(retraining.get("frequency", "monthly")).lower(),
        "min_history_days": int(retraining.get("min_history_days", 365)),
    }

    for env_name, (key, kind) in _ENV_MAP.items():
        if env_name in env and env[env_name] != "":
            values[key] = _coerce_env(env[env_name], kind)

    if values["forecast_horizon"] <= 0:
        raise ValueError(f"forecast_horizon debe ser positivo, recibido: {values['forecast_horizon']}")
    if not values["percentiles"]:
        raise ValueError("forecast.percentiles no puede estar vacío")

    data_cfg = dict(data.get("data") or {})
    sources = dict(data_cfg.get("sources") or {})
    hints = {k: list(v) for k, v in (data_cfg.get("column_hints") or {}).items()}
    aliases = {
        str(k): str(v) for k, v in (data_cfg.get("property_aliases") or {}).items()
    }
    excluded = [str(p) for p in (data_cfg.get("excluded_properties") or [])]
    events_path = str(data_cfg.get("events_path") or "data/events.csv")
    pickup_curve = {
        str(k): v
        for k, v in (data.get("pickup_curve") or {}).items()
        if k in (
            "season_conditional", "holiday_conditional", "max_history_days",
            "min_stays_per_bucket", "min_stays_per_holiday_bucket",
            "season_min_lead", "n_bins", "bin_edges", "pace_adjustment",
        )
    }
    if "pace_adjustment" in pickup_curve:
        pace = dict(pickup_curve["pace_adjustment"] or {})
        pace["enabled"] = bool(pace.get("enabled", False))
        pickup_curve["pace_adjustment"] = pace
    if "season_conditional" in pickup_curve:
        pickup_curve["season_conditional"] = bool(pickup_curve["season_conditional"])
    if "holiday_conditional" in pickup_curve:
        pickup_curve["holiday_conditional"] = bool(pickup_curve["holiday_conditional"])
    for int_key in (
        "max_history_days", "min_stays_per_bucket", "min_stays_per_holiday_bucket",
        "season_min_lead", "n_bins",
    ):
        if int_key in pickup_curve and pickup_curve[int_key] is not None:
            pickup_curve[int_key] = int(pickup_curve[int_key])
    if pickup_curve.get("bin_edges") is not None:
        edges = [int(e) for e in (pickup_curve["bin_edges"] or [])]
        if len(edges) < 2 or any(b <= a for a, b in zip(edges, edges[1:])):
            raise ValueError(
                f"pickup_curve.bin_edges debe ser una lista creciente (>= 2 bordes): {edges}"
            )
        pickup_curve["bin_edges"] = edges

    holidays_cfg = {
        "countries": [str(c).upper() for c in (data.get("holidays") or {}).get("countries") or []],
        "window_days": int((data.get("holidays") or {}).get("window_days", 4)),
    }

    bench_cfg = dict(data.get("benchmark") or {})
    benchmark_cfg = {
        "fold_horizon_days": int(bench_cfg.get("fold_horizon_days", 90)),
        "n_folds": int(bench_cfg.get("n_folds", 4)),
        "n_jobs": int(bench_cfg.get("n_jobs", 1)),
    }

    seg_raw = dict(data.get("segments") or {})
    clip_raw = list(seg_raw.get("reconcile_clip") or [0.5, 2.0])
    if len(clip_raw) != 2:
        raise ValueError(f"segments.reconcile_clip debe tener 2 valores: {clip_raw}")
    clip_lo, clip_hi = float(clip_raw[0]), float(clip_raw[1])
    if not (0 < clip_lo <= clip_hi):
        raise ValueError(f"segments.reconcile_clip inválido: {clip_raw}")
    segments_cfg = {
        "enabled": bool(seg_raw.get("enabled", False)),
        "publish": bool(seg_raw.get("publish", True)),
        "min_obs": int(seg_raw.get("min_obs", 30)),
        "min_rn": int(seg_raw.get("min_rn", 100)),
        "group_others": bool(seg_raw.get("group_others", True)),
        "unknown_policy": str(seg_raw.get("unknown_policy", "others")).lower(),
        "reconcile_clip": [clip_lo, clip_hi],
    }
    rev_raw = dict(data.get("revenue") or {})
    revenue_cfg = {
        "enabled": bool(rev_raw.get("enabled", False)),
        "candidates": [str(c) for c in (rev_raw.get("candidates") or [])],
    }
    adr_raw = dict(data.get("adr") or {})
    _hs_raw = dict(adr_raw.get("high_season") or {})
    adr_cfg = {
        "enabled": bool(adr_raw.get("enabled", False)),
        "publish": bool(adr_raw.get("publish", False)),
        "publish_override": str(adr_raw.get("publish_override") or ""),
        "adr_wmape": float(adr_raw.get("adr_wmape", 0.25)),
        "revenue_wmape": float(adr_raw.get("revenue_wmape", 0.20)),
        "min_obs": int(adr_raw.get("min_obs", 30)),
        "candidates": [str(c) for c in (
            adr_raw.get("candidates") or ["seasonal_naive", "ets", "sarimax"]
        )],
        "bias_correction": dict(adr_raw.get("bias_correction") or {}),
        "rate_mix_path": str(adr_raw.get("rate_mix_path") or ""),
        # mezcla de tarifas en temporada alta (openspec adr-high-season-mix)
        "high_season_mix": str(adr_raw.get("high_season_mix", "property") or ""),
        # ventana de temporada alta de la puerta (openspec adr-gate-high-season)
        "high_season": {
            "enabled": bool(_hs_raw.get("enabled", True)),
            "keys": [str(k) for k in (
                _hs_raw.get("keys") or ["fin_de_ano", "semana_santa"]
            )],
            "adr_wmape": float(_hs_raw.get("adr_wmape", 0.30)),
            "min_obs": int(_hs_raw.get("min_obs", 30)),
            "only_when_in_horizon": bool(_hs_raw.get("only_when_in_horizon", True)),
        },
    }

    mon_cfg_raw = dict(data.get("monitoring") or {})
    _band_defaults = {"short": [0.07, 0.12], "mid": [0.18, 0.22], "long": [0.25, 0.30]}
    bands_raw = dict(mon_cfg_raw.get("benchmark_bands") or {})
    benchmark_bands = {
        horizon: [float(v) for v in bands_raw.get(horizon, defaults)]
        for horizon, defaults in _band_defaults.items()
    }
    monitoring_cfg = {
        "registry_path": str(mon_cfg_raw.get("registry_path") or ""),
        # almacén consolidado para Power BI (openspec powerbi-consolidated-store)
        "powerbi_store_path": str(
            mon_cfg_raw.get("powerbi_store_path", "outputs/powerbi") or ""
        ),
        "drift_current_window_days": int(
            mon_cfg_raw.get("drift_current_window_days", 90)
        ),
        "psi_warning": float(mon_cfg_raw.get("psi_warning", 0.30)),
        "psi_alert": float(mon_cfg_raw.get("psi_alert", 0.50)),
        "bias_correction": dict(mon_cfg_raw.get("bias_correction") or {}),
        "benchmark_bands": benchmark_bands,
        "tracking_signal_alert": float(mon_cfg_raw.get("tracking_signal_alert", 4.0)),
        "interval_recency_decay": float(
            mon_cfg_raw.get("interval_recency_decay", 0.7)
        ),
        "interval_calibration": dict(mon_cfg_raw.get("interval_calibration") or {}),
    }

    return EngineConfig(
        **values,
        sources=sources,
        column_hints=hints,
        property_aliases=aliases,
        excluded_properties=excluded,
        events_path=events_path,
        pickup_curve=pickup_curve,
        holidays=holidays_cfg,
        benchmark=benchmark_cfg,
        monitoring=monitoring_cfg,
        segments=segments_cfg,
        revenue=revenue_cfg,
        adr=adr_cfg,
        log_level=str(data.get("log_level", "INFO")),
        raw=data,
    )
