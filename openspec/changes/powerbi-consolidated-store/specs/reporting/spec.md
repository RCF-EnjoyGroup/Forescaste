# reporting - delta

## ADDED Requirements

### Requirement: Almacén consolidado para Power BI
El sistema SHALL mantener en una carpeta fija un modelo estrella en CSV que acumula el forecast de cada corrida por propiedad, fecha de estancia y segmento, junto con el real, la capacidad, la precisión y las dimensiones de fecha, propiedad y segmento.

#### Scenario: Acumulación por corrida
- **WHEN** termina una corrida de `run_real` (real o `--futuro`)
- **THEN** sus filas se agregan a `fact_forecast.csv` y `fact_precision.csv` con `run_id`, modo y corte
- **THEN** volver a escribir el mismo `run_id` reemplaza sus filas sin duplicarlas
- **THEN** `ultima_corrida` es verdadero solo en la corrida más reciente de cada modo

#### Scenario: Sin doble conteo
- **WHEN** la corrida publica desglose por segmento
- **THEN** `fact_forecast` contiene solo filas de segmento y su suma por propiedad y fecha coincide con el total publicado
- **THEN** sin segmentos publicados, contiene una fila por propiedad y fecha con segmento `Total`
- **THEN** la capacidad vive en `fact_capacidad`, no en `fact_forecast`

#### Scenario: On the books, real y forecast
- **WHEN** se carga el almacén en Power BI
- **THEN** `fact_forecast` trae `otb_rn`, `fc_rn`, `p10_rn`, `p90_rn`, `pickup_esperado_rn`, `fc_revenue`, `fc_adr` y `lead_days`
- **THEN** `fact_real` trae `real_rn` y `real_revenue` por propiedad, fecha y segmento, reescrito en cada corrida desde la fuente de demanda
- **THEN** revenue y ADR quedan vacíos cuando la puerta de publicación no pasó

#### Scenario: Dimensiones
- **WHEN** se escribe el almacén
- **THEN** `dim_fecha` cubre todas las fechas de los hechos con día de semana, mes, año, indicador de feriado y clave de ventana de feriado
- **THEN** `dim_propiedad` declara el modelo de RN y de ADR de la última corrida
