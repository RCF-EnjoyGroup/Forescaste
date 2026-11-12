# Tasks - long-lead-governance

## 1. Panel: el rabillo (>60d) deja de estar escondido

- [x] 1.1 `src/reporting/visual_report.py`: el grupo de banda industria `largo (30d+)` se parte en `medio-largo (30-59d)` y `rabillo (60d+)`, con el mismo pooling ponderado por volumen y el mismo umbral (`long`). Verificar: test con el pooled exacto de cada grupo y que `largo (30d+)` ya no aparece.
- [x] 1.2 La fila de convergencia declara su lente (`backtest T-90..T-1 (as-of)`) para que no se lea como contradicción con la fila del rabillo, que usa la ventana de verificación.

## 2. Documentación técnica: banda de exactitud + regla de consumo

- [x] 2.1 `src/forecasting/runner.py`: `_accuracy_band_md(benchmark_bands)` con la tabla de umbrales por horizonte (fuente HospitalityOS 2026) y la sección renderizada en el doc.
- [x] 2.2 Regla de consumo publicada: ≤ 30d el punto es comprometible a nivel diario; > 60d dirección + banda P10-P90 + granularidad semanal/mensual.
- [x] 2.3 `benchmark_bands` pasa de la config a `_technical_doc` (sin bandas configuradas, la sección se omite).

## 3. Verificación

- [x] 3.1 `tests/test_reporting.py`: grupos actualizados + `test_panel_rabillo_separado_del_grupo_largo`.
- [x] 3.2 `tests/test_long_lead_governance.py`: umbrales publicados, regla de consumo, y omisión limpia sin config.
- [x] 3.3 Reporte regenerado sobre corrida real (`scripts/regen_report.py` sobre copia): `medio-largo (30-59d)` 11.1% y `rabillo (60d+)` 12.6% aparecen como filas propias.
- [ ] 3.4 Suite completa en verde.
