## ADDED Requirements

### Requirement: Manifiesto y registro extendidos a segmento y revenue
El manifiesto y el registro entre corridas SHALL declarar el catálogo de segmentos usado, los campeones por segmento y por target, la brecha de reconciliación segmento→propiedad, los fallbacks por volumen insuficiente y las métricas de revenue; el drift SHALL evaluarse también por segmento y sobre la distribución de revenue.

#### Scenario: Manifiesto con segmentos y targets
- **WHEN** termina una corrida con segmentos y revenue
- **THEN** el manifiesto declara el catálogo, los campeones de RN y revenue por propiedad/segmento, la fuente de la banda de revenue y la brecha de reconciliación
- **THEN** el registro append-only guarda esas métricas para el drift de la próxima corrida

#### Scenario: Drift por segmento
- **WHEN** el mix o la precisión de un segmento cambia más allá del umbral contra la referencia
- **THEN** el sistema alerta identificando propiedad, segmento y magnitud
- **THEN** un segmento con volumen menor al mínimo se declara no evaluable, sin alerta inventada

#### Scenario: Drift de revenue
- **WHEN** el bias o el WMAPE de revenue se deteriora significativamente respecto de la referencia histórica comparable
- **THEN** el sistema genera una alerta propia de revenue, separada de la de RN