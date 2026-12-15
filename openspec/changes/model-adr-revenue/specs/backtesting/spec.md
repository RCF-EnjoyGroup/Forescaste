## ADDED Requirements

### Requirement: Backtest de ADR
El backtest de snapshots SHALL producir y evaluar el ADR modelado en cada corte T-90..T-1, respetando el corte as-of y excluyendo observaciones con RN real cero; sus revisiones SHALL incorporarse al reporte junto a las de revenue.

#### Scenario: Revisiones de ADR por lead
- **WHEN** se reconstruye un snapshot histórico con el target de ADR habilitado
- **THEN** cada corte produce ADR con datos disponibles en ese corte y se compara contra el ADR realizado
- **THEN** la serie de revisiones muestra la evolución del ADR hacia el realizado

#### Scenario: Sin ADR evaluable
- **WHEN** una fecha del backtest no tiene RN real positivas
- **THEN** esa observación se omite del error de ADR y el conteo de exclusiones se reporta