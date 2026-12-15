# forecasting - delta

## MODIFIED Requirements

### Requirement: Champion/challenger con candidatos obligatorios

#### Scenario: Ajuste por ritmo de reservas de la curva de pickup (knob)
- **WHEN** `pickup_curve.pace_adjustment.enabled` está activo
- **THEN** el pickup restante a leads ≥ `min_lead` se escala por el ratio on-the-books al corte / on-the-books a la misma anticipación del año previo (corte − 364 días, ventana `window`), encogido por `weight` y acotado por `clip`, usando solo snapshots ≤ corte
- **THEN** los libros y el cold start no se tocan, y sin evidencia del año previo (`min_otb_ly`) el factor es 1.0
- **THEN** con el knob apagado la curva es bit a bit la actual
- **THEN** el default OFF queda fijado por el A/B walk-forward del 2026-12-15 (`scripts/ab_pickup_pace.py`): WMAPE leads ≥ 30 de 18.70% a 19.09%, las 4 propiedades medibles empeoran y fallan C1–C3
