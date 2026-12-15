# Tasks - fix-vintage-segment-rows

- [x] 1.1 `src/monitoring/accuracy_tracking.py`: `total_rows` aplicado en `_materialized` y `forecast_revision`.
- [x] 1.2 `tests/test_accuracy_tracking.py`: 3 tests de regresión. El vintage con filas de segmento iguala al de solo total, el detalle tiene 1 fila por estancia y la revisión con segmentos contra el total da delta 0. Los 3 fallan con el código previo y la suite de tracking pasa completa (24 passed).
- [x] 1.3 Registro: se retiró `futuro-20261209-1430` (WMAPE 246%), con respaldo `run_registry.backup-20261214.json`.
- [ ] 1.4 Próxima corrida futura: confirmar que el vintage publicado coincide con el recálculo manual (~3.7% WMAPE sobre la añada del 09-dic).
