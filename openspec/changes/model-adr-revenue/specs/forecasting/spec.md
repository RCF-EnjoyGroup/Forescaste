## MODIFIED Requirements

### Requirement: Room Revenue como segundo target
El sistema SHALL pronosticar Room Revenue mediante un modelo de ADR propio, componiendo el punto publicado como `RN publicado × ADR modelado`, con banda P10/P50/P90 derivada de las bandas de RN y ADR; la publicación de revenue SHALL estar condicionada a la puerta de calidad y la consistencia con el forecast de RN SHALL verificarse antes de escribir entregables.

#### Scenario: Selección por target
- **WHEN** el campeón de RN de una propiedad difiere del campeón de ADR
- **THEN** cada target opera su propio campeón y el manifiesto declara ambos
- **THEN** un modelo que gana en RN no se declara automáticamente campeón de ADR

#### Scenario: Banda de revenue
- **WHEN** se publican los percentiles de revenue
- **THEN** p10 ≤ p50 ≤ p90 y el p50 coincide con el revenue publicado
- **THEN** la banda no se recorta a la capacidad física (la capacidad limita RN, no el ingreso) pero su punto sí refleja el techo de RN aplicado

#### Scenario: ADR implícito
- **WHEN** se publica ADR
- **THEN** ADR = revenue publicado / RN publicado y es nulo cuando RN = 0
- **THEN** la inconsistencia entre ambos puntos se detecta y se reporta antes de publicar

#### Scenario: ADR modelado
- **WHEN** se publica ADR
- **THEN** ADR = revenue publicado / RN publicado y es nulo cuando RN = 0
- **THEN** el ADR publicado proviene del modelo de ADR, no de dividir un revenue pronosticado
- **THEN** la inconsistencia entre ambos puntos se detecta y se reporta antes de publicar