# Tasks - powerbi-consolidated-store

- [x] 1.1 `src/reporting/powerbi_store.py`: `update_powerbi_store()` con los 7 archivos, upsert por `run_id` y `ultima_corrida`.
- [x] 1.2 `src/config.py` y `config.yaml`: `monitoring.powerbi_store_path` (default `outputs/powerbi`; vacío = apagado).
- [x] 1.3 `src/forecasting/run_real.py`: llamar al almacén al final de cada corrida (nunca rompe la corrida).
- [x] 1.4 Tests (`tests/test_powerbi_store.py`): sin doble conteo, upsert idempotente, `ultima_corrida` por modo, fila `Total` sin segmentos, real separado, dimensiones completas.
- [x] 1.5 README: sección del almacén consolidado.
- [x] 1.6 Suite completa en verde.
