## ADDED Requirements

### Requirement: Métricas de Room Revenue y ADR
El sistema SHALL calcular MAPE, WMAPE, MAE, RMSE y Bias sobre Room Revenue además de las métricas de Room Nights, y SHALL evaluar el ADR solo en fechas con RN mayor que cero.

#### Scenario: Métricas de revenue
- **WHEN** termina una evaluación con revenue disponible
- **THEN** se reportan las cinco métricas en escala monetaria con la misma definición usada para RN
- **THEN** las observaciones con actual = 0 se excluyen del MAPE y se informa cuántas fueron

#### Scenario: ADR evaluado solo donde existe
- **WHEN** una fecha tiene RN real cero
- **THEN** esa observación no entra al error de ADR
- **THEN** el conteo de observaciones evaluadas de ADR se reporta

#### Scenario: Consistencia RN ↔ revenue
- **WHEN** se comparan los dos forecasts publicados
- **THEN** el revenue implícito `RN × ADR` se contrasta con el revenue publicado y la diferencia se reporta como métrica de consistencia

### Requirement: Precisión por segmento
El sistema SHALL calcular el desglose de accuracy por segmento de mercado, con el mismo conjunto de métricas y una guarda de volumen mínimo: un segmento bajo el umbral SHALL agregarse en el grupo de lectura `Otros` y su exclusión SHALL declararse.

#### Scenario: Tabla por segmento
- **WHEN** se evalúa un forecast multi-segmento
- **THEN** existe una fila por segmento con WMAPE, MAPE, MAE, RMSE, Bias y n_obs
- **THEN** el MAPE de un segmento con reales diarios pequeños lleva la advertencia de denominador chico

#### Scenario: Guarda de volumen
- **WHEN** un segmento no alcanza el mínimo de observaciones configurado
- **THEN** no se publica su métrica individual y se agrega a `Otros`
- **THEN** el reporte declara qué segmentos quedaron agregados y por qué