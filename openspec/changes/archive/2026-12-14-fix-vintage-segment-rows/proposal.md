# Proposal - fix-vintage-segment-rows

## Contexto

Desde que el dataset publicado (`future_forecast_dataset.csv`) incluye la capa
por segmento (corrida `futuro-20261209-1822`), cada (propiedad, estancia) trae
la fila total `market_segment = ALL` más una fila por segmento que suma a ese
total. CORIN, con un solo segmento elegible, además duplica el total (ALL y
Transient).

El tracking vintage (`score_vintage`/`vintage_detail`) y la revisión entre
corridas (`forecast_revision`) no filtraban la fila total:

- **Vintage**: cada fila de segmento se comparaba contra el real TOTAL de la
  propiedad. En `real-20261214-1356` se publicó WMAPE vintage 58.4%, sesgo
  −57% y tracking signal −122 (125 filas para 30 estancias). Recalculado con
  la fila ALL, el resultado es WMAPE 3.7%, sesgo +2.0% y cobertura de banda
  ~97%.
- **Revisión**: el total "anterior" sumaba ALL más los segmentos (≈2×), así
  que se publicó −52.4% (real) y −49.7% (futuro) de revisión espuria.

Además, la corrida `futuro-20261209-1430` quedó en el registro con WMAPE 246%
y contaminaba las referencias de drift y el expediente de añadas.

## Decisión

1. `src/monitoring/accuracy_tracking.py`: helper `total_rows(df)`. Conserva
   solo la fila total (`ALL`/`TOTAL` o sin segmento) y deduplica por
   (propiedad, estancia). Se aplica en `_materialized` (vintage y detalle) y
   en `forecast_revision` (ambos lados). Los datasets antiguos sin columna de
   segmento pasan tal cual.
2. Registro: se retiró el registro `futuro-20261209-1430`. El respaldo quedó
   en `outputs/monitoring/run_registry.backup-20261214.json`.

## Impacto

- Las alertas de vintage, tracking signal y revisión vuelven a medir el
  artefacto publicado a nivel propiedad.
- Sin cambios en el forecast, las métricas de la ventana ni las bandas.
