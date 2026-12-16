# forecasting - delta

## ADDED Requirements

### Requirement: Gate de consistencia de la corrección de sesgo (evaluado, sin cambios)
El sistema SHALL mantener el gate de consistencia de la corrección de sesgo por (propiedad, banda de lead) en 75% de los folds, porque relajarlo no cumplió los criterios pre-registrados.

#### Scenario: Veredicto del 2026-12-16
- **WHEN** se evaluó `min_consistency: 0.5`, `fold_recency_decay: 0.7` y ambos en un walk-forward de 4 ventanas (`scripts/ab_bias_gate_long_leads.py`)
- **THEN** el mejor brazo bajó el WMAPE a leads 30–89 solo de 15.77% a 15.63% (pedía −0.5 pp) y empeoró el |sesgo|; la corrección de sesgo no cambia
