# data-ingestion - delta

## ADDED Requirements

### Requirement: Población de la fuente definida en la extracción

El sistema SHALL declarar en el contrato de exportación la población de las fuentes: los segmentos no operativos (p. ej. `Complimentary`) se excluyen en la extracción de demanda y pickup por igual, mediante un anti-join que NO descarte filas con segmento sin mapeo; el motor SHALL seguir leyendo los mismos archivos agregados sin cambios de código.

#### Scenario: Exclusión aplicada en demanda y pickup
- **WHEN** Sistemas ejecuta los queries de `demand_daily` y `pickup_by_lead`
- **THEN** ambos excluyen las filas del segmento `Complimentary` con el mismo patrón (`NOT EXISTS` contra `enjoy_segment`)
- **THEN** la conversión libro→real se calcula sobre la misma población en ambos agregados

#### Scenario: Segmento sin mapeo se conserva
- **WHEN** una fila tiene un `eh_segment` que no existe en la tabla de segmentos
- **THEN** la fila se conserva (el anti-join no descarta por ausencia de mapeo)
- **THEN** solo se excluyen las filas explícitamente marcadas como segmento no operativo

#### Scenario: Capacidad sin cambio
- **WHEN** Sistemas exporta `capacity_daily`
- **THEN** el query de capacidad no cambia (lee `public.enjoy_inventory`, sin segmentos)
