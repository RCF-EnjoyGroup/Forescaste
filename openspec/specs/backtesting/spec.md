# backtesting Specification

## Purpose

Define el framework de backtesting que simula snapshots históricos (T-90 … T-1) y el tracking de revisiones del forecast contra el Actual.

## Requirements

### Requirement: Backtesting de snapshots históricos
El sistema SHALL construir un framework de backtesting que, para una fecha de estancia futura, simule cómo habría sido el forecast cuando faltaban 90, 60, 30, 14, 7, 3 y 1 día; el backtest SHALL soportar múltiples propiedades y ejecutarse en la corrida productiva.

#### Scenario: Simulación por lead
- **WHEN** se ejecuta el backtest para una fecha de estancia
- **THEN** se generan forecasts en cada corte de lead configurado usando solo la información disponible en ese corte
- **THEN** cada forecast se compara con el Room Nights final observado

#### Scenario: Integridad del backtest
- **WHEN** se reconstruye un snapshot histórico
- **THEN** ningún dato posterior al corte del snapshot participa en features ni en targets de ese corte

#### Scenario: Backtest multi-propiedad
- **WHEN** el portafolio tiene varias propiedades
- **THEN** el backtest se ejecuta por propiedad y las comparaciones contra reales conservan la dimensión propiedad sin que unas pisen a otras

#### Scenario: Backtest en la corrida productiva
- **WHEN** se ejecuta una corrida productiva con reales observados disponibles
- **THEN** el backtest se ejecuta sobre una muestra representativa de fechas de estancia con cortes por lead
- **THEN** sus resultados se persisten en el Backtesting Report de la corrida


### Requirement: Tracking de revisiones del forecast
El sistema SHALL almacenar snapshots de forecast para comparar `Forecast T-90` vs `T-60` vs `T-30` vs `T-14` vs `T-7` vs `Actual`.

#### Scenario: Serie de revisiones
- **WHEN** se generan forecasts en múltiples anticipos para la misma fecha de estancia
- **THEN** cada snapshot queda persistido con su fecha de forecast (forecast_date) y lead_days
- **THEN** la evolución de la expectativa hacia el Actual es reconstruible

#### Scenario: Cambio de expectativa
- **WHEN** la expectativa entre dos revisiones cambia significativamente
- **THEN** el sistema reporta la variación para que Revenue Management pueda interpretarla


### Requirement: Evaluación honesta del backtest
El sistema SHALL reportar las mismas métricas (MAPE, WMAPE, MAE, RMSE, Bias) sobre los resultados del backtest, incluyendo el desglose por lead time y por propiedad.

#### Scenario: Métricas del backtest
- **WHEN** termina el backtesting
- **THEN** se publican las métricas globales y por banda de lead calculadas sobre los snapshots simulados

#### Scenario: Métricas por propiedad
- **WHEN** el backtest cubre varias propiedades
- **THEN** las métricas se reportan también por propiedad

### Requirement: Backtest de revenue y segmento
El backtest de snapshots SHALL producir, en cada corte de lead, el forecast de Room Revenue y el desglose por segmento además del de Room Nights, y SHALL evaluarlos con las mismas métricas, respetando la regla de no usar información posterior al corte.

#### Scenario: Revisiones por lead con revenue
- **WHEN** se reconstruye un snapshot histórico
- **THEN** cada corte produce RN, revenue y segmentos con la información disponible en ese corte
- **THEN** la serie de revisiones T-90…T-1 incluye la evolución del revenue, no solo la de RN

#### Scenario: Métricas del backtest por segmento
- **WHEN** termina el backtesting
- **THEN** las métricas de revenue y por segmento se publican por banda de lead y por propiedad
- **THEN** un segmento sin observaciones suficientes en el backtest se declara no evaluable, sin inventar métricas
