# monitoring - delta

## MODIFIED Requirements

### Requirement: Estado entre corridas (registro)

#### Scenario: Tracking vintage del forecast publicado
- **THEN** el vintage, su detalle por estancia y la revisión entre corridas se calculan SOLO sobre la fila total por (propiedad, estancia) (`market_segment = ALL`, deduplicada); las filas por segmento del dataset publicado nunca se comparan contra el real total de la propiedad ni se suman al total de la revisión
