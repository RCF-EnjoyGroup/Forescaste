## ADDED Requirements

### Requirement: Drift de ADR y mix tarifario
El manifiesto y el registro entre corridas SHALL declarar el campeón de ADR, la fuente de mezcla tarifaria, la puerta evaluada y las métricas de ADR; el monitoreo SHALL detectar drift de ADR y de la participación por segmento con guarda de volumen.

#### Scenario: Estado de ADR entre corridas
- **WHEN** termina una corrida con ADR habilitado
- **THEN** el registro guarda campeón, WMAPE, sesgo y banda de ADR por propiedad
- **THEN** la corrida siguiente compara contra ese estado real, no contra un placeholder

#### Scenario: Drift de mix
- **WHEN** la participación de un segmento en el revenue cambia más allá del umbral contra la referencia
- **THEN** el sistema alerta identificando propiedad, segmento y magnitud
- **WHEN** el segmento no alcanza la guarda de volumen
- **THEN** se declara no evaluable y no se genera una alerta inventada