# forecasting - delta

## MODIFIED Requirements

### Requirement: Corrección de bias del punto por (propiedad, banda)

#### Scenario: Rabillo largo agrupado bajo knob (pool_long_tail)
- **WHEN** `monitoring.bias_correction.pool_long_tail` está activo
- **THEN** las bandas `60-89` y `90+` comparten UNA celda de estimación `(propiedad, "60+")`, porque con 4 folds × 90d de horizonte el lead 90 produce 4 observaciones por propiedad — siempre bajo `min_obs` — y su sesgo queda sin corregir por construcción (medido en `real-20261111-0842`: las 6 celdas `90+` bloqueadas con `n<20 o sin reales` y bias +16.9% en el backtest)
- **THEN** los gates de la celda (consistencia de signo entre folds, `min_obs`, shrinkage por muestra, clip `max_rel`) operan sobre la celda agrupada (~124 observaciones)
- **THEN** la composición es `celda agrupada → celda propia de la banda → 1.0`: una celda agrupada bloqueada por signos opuestos entre bandas NO borra una corrección que la banda canónica ya tenía
- **THEN** el factor se publica EXPANDIDO a las bandas canónicas — el dataset publicado (`bias_correction_factor`), los residuos de banda, el dataset Power BI y la cuadrícula del manifiesto mantienen su forma; cada celda del rabillo declara además `cal_band`, `cal_n_obs`, `cal_rel_bias`, `cal_consistency`, `cal_factor`, `cal_applied`, `cal_reason` y `source` (`pool`/`band`/`none`) para auditar la agregación
- **THEN** con `pool_long_tail: false` la estimación es bit a bit la actual (una celda por banda canónica)
- **THEN** con `seasonal_cells` activo, las celdas estacionales del rabillo se estiman sobre `(propiedad, "60+", temporada)` y la escalera hereda el factor compuesto de la banda canónica
- **THEN** el default queda fijado por el A/B del 2026-11-12 (`scripts/ab_bias_tail_pool.py`, 2 corridas de verificación, mismo corte y mismo estado de registro): veredicto registrado en `tasks.md`
