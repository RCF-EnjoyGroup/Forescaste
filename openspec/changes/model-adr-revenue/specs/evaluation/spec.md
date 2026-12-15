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

#### Scenario: Puerta en modo futuro (sin revenue en la ventana evaluada)
- **WHEN** la corrida es `--futuro` y la evaluación inyectada (backtest T-h) solo pronostica RN, sin pares revenue real vs forecast
- **THEN** la puerta hereda WMAPE de ADR, WMAPE de revenue y n_obs de la última corrida de verificación (`real`) del registro y los compara con los umbrales vigentes
- **THEN** `metrics_source` de la puerta declara `verification_run:<run_id> (corte <fecha>)`
- **THEN** sin corrida de verificación con RR/ADR en el registro la puerta falla con motivo «sin revenue evaluable» y los campos de revenue/ADR quedan `null`
- **THEN** una propiedad o segmento sin pares válidos de revenue se declara con nota y `n_obs = 0`; la corrida nunca se interrumpe por métricas de revenue
