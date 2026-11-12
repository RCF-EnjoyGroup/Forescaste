# Tasks - bias-tail-pool

## 1. Helper de banda de calibración

- [x] 1.1 `src/evaluation/breakdowns.py`: `LONG_TAIL_BANDS`, `LONG_TAIL_CAL_BAND` y `calibration_band(lead_days)` — leads ≥ 60 comparten celda de calibración, el resto mantiene la banda canónica. Verificar: unit test del mapeo (45 → `30-59`, 60/89/90/365 → `60+`).
- [x] 1.2 Sin cambios en `lead_band` ni en `LEAD_LABELS`: el reporte y la cuadrícula del manifiesto conservan las 7 bandas canónicas.

## 2. Estimación agrupada con composición honesta

- [x] 2.1 `src/forecasting/core.py:lead_bias_factors`: parámetro `pool_long_tail`, columna `cal_band`, estimación sobre `(propiedad, cal_band)` y EXPANSIÓN del factor a las bandas canónicas al publicar (`apply_bias_factors` y los residuos de banda no cambian de forma).
- [x] 2.2 Composición `celda agrupada → celda propia de la banda → 1.0`: una celda agrupada bloqueada NUNCA borra una corrección que la banda ya tenía (regresión encontrada por el A/B: FIESTA 60-89 pasó de ×1.0445 a 1.0 con WMAPE 5.6%→8.5% al mezclar signos opuestos).
- [x] 2.3 Detalle del manifiesto por celda canónica: `cal_band`, `cal_n_obs`, `cal_rel_bias`, `cal_consistency`, `cal_factor`, `cal_applied`, `cal_reason`, `source` (`pool`/`band`/`none`), `n_obs` y `rel_bias_banda` propios de la banda.
- [x] 2.4 Rama estacional: las celdas `(propiedad, "60+", temporada)` se estiman agrupadas y la escalera hereda el factor COMPUESTO de la banda canónica (`seasonal_cells` sigue OFF por defecte; el A/B del 2026-10-30 fue negativo).

## 3. Cableado del knob

- [x] 3.1 `config.yaml`: `monitoring.bias_correction.pool_long_tail` con el comentario de evidencia (n=4 en 90+, sesgo +16.9% sin corregir, criterios del A/B).
- [x] 3.2 `src/forecasting/runner.py`: pasa el knob a `lead_bias_factors`.
- [x] 3.3 `src/forecasting/run_real.py:per_property_backtest`: kwarg `pool_long_tail` para que la evaluación mida literalmente lo que publicaría el runner.

## 4. Tests

- [x] 4.1 `tests/test_bias_tail_pool.py` (10 casos): helper de mapeo, defecto registrado (90+ bloqueada con n=4), corrección agrupada, modo desactivado bit a bit, respeto de gates, **no borrar correcciones de banda**, transparencia del manifiesto, aplicación al punto publicado y knob en config.
- [x] 4.2 Suite completa verde (`python -m pytest -q`): 499 passed, 1 skipped.

## 5. A/B y veredicto

- [x] 5.1 `scripts/ab_bias_tail_pool.py`: comparación pareada de 2 corridas sobre la ventana de verificación, por banda, por propiedad × rabillo, celdas corregidas y cobertura; veredicto contra los 5 criterios pre-registrados.
- [x] 5.2 Primera pasada del A/B (sin composición): FALLA criterios 1/2/5 — la agregación restaba la corrección de FIESTA. Evidencia archivada en el diseño.
- [x] 5.3 Segunda pasada con composición (2 corridas nuevas, mismo corte, mismo estado de registro).
- [x] 5.4 Veredicto y default final según los criterios.

### Veredicto del A/B (2026-11-12, corte 2026-08-12, n=539)

Corridas: `real-20261112-1028` (control, knob OFF) vs `real-20261112-1034`
(tratamiento, knob ON). Lente: ventana de verificación (forecast
publicado vs reales) — el `backtesting_report.json` mide el campeón por su
cuenta (sin corrección de bias), así que es idéntico en los dos brazos por
construcción.

| criterio | resultado |
|---|---|
| 1. WMAPE 60-89 no sube > 1pp | **OK** 12.39% → 12.35% |
| 2. \|bias\| 60-89 no empeora en ninguna propiedad | **OK** (SJOSL 46.15%→44.47%, LIREL 4.04%→3.90%, resto idéntico) |
| 3. celdas 90+ corregidas (antes 0) | **OK** LIREL ×1.0734 y SJOSL ×0.915 |
| 4. cobertura por propiedad no empeora | **OK** 4/6 fuera de ±7.5pp en ambos brazos |
| 5. WMAPE global no empeora > 0.5pp | **OK** 11.89% → 11.87% |

**La composición agrupada → propia → 1.0 se validó contra el defecto que
el A/B encontró**: en la primera pasada (sin fallback) la celda agrupada
de FIESTA se bloqueaba por consistencia 50% (señales opuestas entre 60-89
y 90+) y FIESTA **perdía** la corrección que ya tenía (×1.0445 → 1.0), con
WMAPE 5.62% → 8.49% a 60-89 (la propiedad que domina el volumen) y global
11.89% → 12.53%. Con el fallback, FIESTA recupera su factor vía
`source="band"` y el agregado solo AJUSTA donde la evidencia agrupada pasa
gates: LIREL 1.0748 → 1.0734 y SJOSL 0.9257 → 0.915, más las dos celdas
90+ que antes no podían corregirse (n=4).

**DECISIÓN: default `pool_long_tail: true`** — activa una corrección que
antes era imposible (2 celdas 90+) sin degradar ninguna banda ni
propiedad. La ventana de verificación solo tiene 1 estancia a lead 90 por
propiedad (6 obs), así que el efecto de la corrección a 90+ se verá en las
corridas siguientes; el knob queda documentado para apagarse desde config
sin tocar código.
