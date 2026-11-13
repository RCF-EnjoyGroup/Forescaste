# forecasting - delta

## MODIFIED Requirements

### Requirement: Selección de modelo por propiedad con histéresis

#### Scenario: Override exige margen de materialidad
- **WHEN** el ganador local de una propiedad no es el campeón global (o difiere del incumbente de la corrida anterior)
- **THEN** solo desplaza si lo supera por el margen de materialidad configurado (default 10% relativo del score compuesto en esa propiedad; evidencia del notebook de validación de selección del 13-nov: con 5% el caso FIESTA 11→12-nov cruzó el umbral con ratio 0.924, ventaja dentro del ruido muestral de 4 folds, y el cambio costó +3.72 pp de WMAPE y −8.84 pp de sesgo realizado)
- **THEN** dentro del margen la propiedad retiene al incumbente/campeón global y la retención queda documentada en el fallback con los scores
- **THEN** el margen es una constante documentada (`PROPERTY_OVERRIDE_MARGIN` en `src/evaluation/selection.py`) con su criterio de revisión: si un override que el margen bloquea resulta bueno en la ventana verificada, se documenta y se revisa el default
