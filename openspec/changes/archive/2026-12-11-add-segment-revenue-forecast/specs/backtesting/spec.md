## ADDED Requirements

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