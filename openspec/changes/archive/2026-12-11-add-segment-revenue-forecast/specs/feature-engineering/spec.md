## ADDED Requirements

### Requirement: Features por segmento y de ADR
El sistema SHALL generar, para cada `Property × Segment`, features de mix (participación del segmento en RN), lags y medias rolling del segmento, pickup esperado por segmento y banda de lead, y ADR (`room_revenue / RN`); todas las features SHALL calcularse en orden temporal usando solo historia anterior al corte.

#### Scenario: Features as-of por segmento
- **WHEN** se calcula una feature para una fecha de estancia
- **THEN** los lags y rollings del segmento usan solo observaciones de ese segmento anteriores a la fecha de corte
- **THEN** el mix del segmento se calcula con la ventana de recencia configurada y sin leer reales posteriores

#### Scenario: Segmento con historia insuficiente
- **WHEN** un segmento no acumula historia suficiente para sus features propias
- **THEN** usa las features del total de la propiedad como fallback
- **THEN** el fallback queda registrado por propiedad y segmento

#### Scenario: ADR con RN cero
- **WHEN** las Room Nights de una fecha son cero
- **THEN** el ADR resultante es nulo y nunca infinito ni una división por cero
- **THEN** los lags de ADR saltan esa observación sin desplazar la semántica temporal