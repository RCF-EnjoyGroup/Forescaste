# Proposal - speed-up-feature-building

## Contexto

Perfilado de `run_real` (verificación, 2026-12-18, cProfile sobre una corrida
aislada del registro y del almacén Power BI): 2803 s con perfilador. El 69%
del tiempo está en `_ml_row` (construcción de features de los candidatos ML)
y el 44% solo en `HolidayCalendar.days_to_nearest`, que resta todo el índice
de feriados por cada fila (4.6 M llamadas). El entrenamiento de los modelos
(CatBoost, LightGBM, XGBoost, statsmodels) suma menos de 2 minutos.

Causa: el panel de entrenamiento ML trae ~90 leads por estancia y las
features de serie (lags, rolling) y calendario dependen solo de la estancia,
pero se recalculaban por fila. `window_key` (curva de pickup) repite el mismo
patrón (7.2 M llamadas).

## Decisión

Cambio de rendimiento sin cambio de resultados:

1. `_fit_ml` calcula las features por estancia una vez y cada fila del panel
   agrega solo su `current_booked_rn` y `lead_days`.
2. `HolidayCalendar` memoiza `days_to_nearest` y `window_key` por fecha (el
   calendario es inmutable; los memos están fuera de init/compare/repr).

## Verificación

- Benchmark RN (`real_fold_metrics`, 4 folds × 6 propiedades × 7 candidatos):
  290 s → 72 s; `fold_metrics`, `error_panel` y `fold_predictions`
  idénticos con `assert_frame_equal(check_exact=True)`.
- Corrida completa de verificación antes/después: entregables comparados
  celda a celda (ver tasks).

## Fuera de alcance (propuestas siguientes)

- Paralelizar folds × propiedades en `real_fold_metrics`.
- Predicción ML recursiva con arreglos en lugar de DataFrames de una fila.
