## ADDED Requirements

### Requirement: Mezcla tarifaria opcional
El sistema SHALL admitir una fuente opcional de mezcla tarifaria por propiedad, fecha y segmento con `ratecode` o tipo de habitación, detectándola por rol sin asumir nombres exactos; su ausencia SHALL declararse sin detener la corrida RN.

#### Scenario: Fuente de tarifa presente
- **WHEN** la fuente opcional trae propiedad, fecha y código de tarifa o tipo de habitación
- **THEN** el loader asigna los roles y la mezcla viaja a las features de ADR
- **THEN** la fuente queda declarada en el Data Quality Report

#### Scenario: Fuente ausente
- **WHEN** no se configura la ruta de la fuente de tarifa
- **THEN** el motor corre con las variables existentes y la ausencia queda registrada como advertencia

#### Scenario: Segmento sin mapeo de tarifa
- **WHEN** un ratecode no existe en el catálogo de tarifas
- **THEN** se reporta y se agrupa en `Otros` según la política configurada, sin descartar RN