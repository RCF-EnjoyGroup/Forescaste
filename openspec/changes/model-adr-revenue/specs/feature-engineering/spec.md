## ADDED Requirements

### Requirement: Features de mix tarifario y ADR modelado
El sistema SHALL generar features as-of de ADR histórico (lags y rolling por propiedad y segmento), participación de cada segmento en el ingreso y —si existe la fuente— participación por ratecode/tipo de habitación; toda feature SHALL excluir el target de la propia fila.

#### Scenario: Lags de ADR alineados a calendario
- **WHEN** una fecha no tiene ADR observado
- **THEN** el lag queda nulo y no desplaza la semántica temporal de los días siguientes

#### Scenario: Mix de ingreso por segmento
- **WHEN** se calcula la participación de un segmento en el revenue de una fecha
- **THEN** se usa revenue agregado por propiedad y fecha y solo historia anterior al corte

#### Scenario: Mix tarifario ausente
- **WHEN** no hay exportación de ratecode/tipo de habitación
- **THEN** las features de tarifa se omiten y la omisión queda atribuida por propiedad