# forecasting - delta

## ADDED Requirements

### Requirement: Liberación de bloqueos por segmento (evaluada, no adoptada)
El sistema SHALL mantener la medición de liberación de bloqueos por (propiedad, segmento, banda de lead) como herramienta de diagnóstico as-of, y SHALL NOT aplicarla al forecast de segmentos mientras no cumpla los criterios pre-registrados.

#### Scenario: Medición as-of
- **WHEN** se calcula el factor de liberación para un corte
- **THEN** solo se usan snapshots ≤ corte de estancias ya ocurridas en los 365 días previos, encogidos hacia 1.0 y acotados

#### Scenario: Veredicto del 2026-12-16
- **THEN** el A/B (`scripts/ab_segment_block_wash.py`, 26 cortes) bajó el WMAPE de Contract de 37.2% a 34.2% y el sesgo de +24.5% a +8.9%, pero falló C1 (pedía −10% relativo) y C3 (VILLAS +2.0 pp); el forecast de segmentos no cambia
