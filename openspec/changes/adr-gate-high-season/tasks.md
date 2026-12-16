# Tasks - adr-gate-high-season

- [x] 1.1 `config.yaml` y `src/config.py`: bloque `adr.high_season` (`enabled`, `keys`, `adr_wmape`, `min_obs`, `only_when_in_horizon`).
- [x] 1.2 `src/forecasting/runner.py`: `_high_season_adr_check()` sobre `adr_fold_predictions` filtradas al modelo operativo y a las claves de temporada alta del calendario de la corrida.
- [x] 1.3 Integrar la condición en la puerta de verificación y en la heredada de `--futuro`; `gate["high_season"]` con métricas, desglose, `applies` y motivos.
- [x] 1.4 Tests (`tests/test_adr_gate_high_season.py`): pasa/falla por umbral, no evaluable, fuera de horizonte no bloquea, knob apagado, solo modelo operativo.
- [x] 1.5 Suite completa en verde.
