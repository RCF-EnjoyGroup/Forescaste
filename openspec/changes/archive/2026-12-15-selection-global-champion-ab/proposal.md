# Proposal - selection-global-champion-ab

## Contexto

La revisión del 14-dic propuso simplificar la selección por propiedad a
`pickup_curve` único (el campeón global), porque el DM test global empata
pickup_curve y catboost (p≈0.6) y hubo churn de modelos en FIESTA y MARINA.
La política "campeón global único" no estaba entre las evaluadas en
`notebooks/validacion_seleccion.ipynb` (P0–P3).

## A/B (2026-12-15, sin cambio de código)

Corrida real, corte 2026-09-14, mismos datos y mismo registro:

- Brazo A: selección actual (FIESTA = catboost, resto = pickup_curve).
- Brazo B: pickup_curve para todas las propiedades (patch temporal del runner).

| | WMAPE | bias | WMAPE FIESTA | cobertura FIESTA |
|---|---|---|---|---|
| A | 9.73% | −3.0% | 4.7% | 100% |
| B | 10.99% | −1.0% | 6.6% | 95.6% |

En los folds de selección (4 × 90d), catboost gana a pickup_curve en FIESTA
en los 4 folds (media 9.4% vs 18.2%). pickup_curve sub-pronostica FIESTA
entre −10% y −19% en 3 de 4 folds.

## Veredicto

**Se mantiene la selección actual.** El override por propiedad de FIESTA está
justificado. En FIESTA los tres GBM (catboost, lightgbm y xgboost) empatan
(9.4–9.6% en folds), así que el churn entre ellos es de bajo costo, a
diferencia de un cambio hacia seasonal_naive o pickup_curve. Evidencia en
`outputs/ab_seleccion/`.
