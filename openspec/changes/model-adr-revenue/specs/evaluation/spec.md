## ADDED Requirements

### Requirement: Puerta de publicación de revenue
El sistema SHALL medir en cada corrida de verificación el WMAPE de ADR y de Room Revenue, junto con n_obs y sesgo, y SHALL decidir explícitamente si la corrida publica revenue o queda en sombra según los umbrales configurados.

#### Scenario: Medición de la puerta
- **WHEN** el target de revenue está habilitado
- **THEN** el accuracy report publica WMAPE, MAPE, MAE, RMSE, bias y n_obs de revenue y de ADR por propiedad y global
- **THEN** el ADR se mide solo en fechas con RN publicadas mayores que cero

#### Scenario: Decisión documentada
- **WHEN** la corrida no supera la puerta
- **THEN** el manifiesto declara la métrica que falló, su umbral y la ventana medida
- **THEN** los campos de revenue y ADR se serializan como `null` sin borrar las métricas de la sombra

#### Scenario: Guarda de volumen
- **WHEN** una propiedad no alcanza el mínimo de observaciones de ADR
- **THEN** su puerta individual se declara no evaluable y no bloquea por sí sola al portafolio