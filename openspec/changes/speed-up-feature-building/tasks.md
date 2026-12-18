# Tasks - speed-up-feature-building

- [x] Perfilar `run_real` por etapa y por función (cProfile, corrida aislada)
- [x] Memoizar `days_to_nearest` y `window_key` en `HolidayCalendar`
- [x] Features ML por estancia en `_fit_ml`
- [x] Test de igualdad de features (`tests/test_feature_speedup.py`)
- [x] Benchmark RN antes/después: idéntico, 290 s → 72 s
- [x] Corrida completa antes/después: entregables idénticos (solo cambia `forecast_run_timestamp`); benchmarks 73+129+70+22 s y end-to-end 144 s, total 441 s (antes ≈ 23 min estimados: 2803 s con perfilador, que en el benchmark RN duplicaba el tiempo)
