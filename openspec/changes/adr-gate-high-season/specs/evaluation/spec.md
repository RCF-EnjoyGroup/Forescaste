# evaluation - delta

## ADDED Requirements

### Requirement: Ventana de temporada alta en la puerta de revenue
El sistema SHALL evaluar el ADR en una ventana de temporada alta, definida por claves del calendario de feriados de la corrida, y SHALL bloquear la publicación de RR/ADR cuando el horizonte incluye temporada alta y el error de ADR en esa ventana supera su umbral o no es evaluable.

#### Scenario: Medición sobre los folds de ADR
- **WHEN** el modelo de ADR está habilitado y hay predicciones de folds de ADR
- **THEN** la métrica de temporada alta usa solo las filas del modelo operativo de cada propiedad cuya fecha de estancia cae en una ventana de feriado con clave en `adr.high_season.keys`
- **THEN** la puerta publica WMAPE, sesgo y n_obs agregados, y el desglose por propiedad y por clave de feriado
- **THEN** la misma medición aplica en `real` y en `--futuro`, porque los folds tesian el año previo al corte

#### Scenario: Horizonte con temporada alta
- **WHEN** el horizonte publicado contiene al menos una fecha de temporada alta y `only_when_in_horizon` está activo
- **THEN** la puerta falla si el WMAPE de ADR de temporada alta es ≥ `adr.high_season.adr_wmape`, con motivo, valor y umbral en el manifiesto
- **THEN** la puerta falla con motivo «temporada alta no evaluable» si n_obs < `adr.high_season.min_obs`

#### Scenario: Horizonte sin temporada alta
- **WHEN** el horizonte publicado no contiene fechas de temporada alta
- **THEN** la métrica se reporta igual, `applies = false`, y no agrega motivos de falla

#### Scenario: Knob apagado
- **WHEN** `adr.high_season.enabled` es falso
- **THEN** la puerta es idéntica a la anterior y el manifiesto declara la condición deshabilitada
