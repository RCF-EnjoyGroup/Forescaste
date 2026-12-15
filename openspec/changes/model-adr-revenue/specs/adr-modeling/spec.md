## Purpose

Define el modelado del ADR como target propio del motor: variables de mezcla tarifaria, selección de campeón, banda de incertidumbre y una puerta de publicación medible antes de poblar Room Revenue en los entregables.

## ADDED Requirements

### Requirement: Target ADR y composición del revenue
El sistema SHALL modelar el ADR como variable objetivo a granularidad `Property × Segment × Stay Date` y SHALL componer Room Revenue publicado como `RN publicado × ADR modelado`; el ADR SHALL ser nulo cuando las RN publicadas sean cero.

#### Scenario: ADR con RN positivas
- **WHEN** una fecha tiene RN publicadas mayores que cero y revenue observado
- **THEN** el ADR observado es `room_revenue / RN` y entra al entrenamiento solo con historia anterior al corte
- **THEN** el ADR publicado sale del modelo de ADR, no de dividir el revenue pronosticado entre las RN

#### Scenario: Revenue compuesto
- **WHEN** se publica Room Revenue con el target habilitado y la puerta superada
- **THEN** `final_forecast_revenue = final_forecast_rn × adr_forecast` y la jerarquía por segmento reconcilia ambos totales

#### Scenario: Fechas sin RN
- **WHEN** las RN publicadas de una fecha son cero
- **THEN** el ADR y el revenue son nulos y nunca infinitos ni inventados

### Requirement: Modelo de ADR con mix tarifario
El sistema SHALL evaluar candidatos propios de ADR con features de mix de segmento, calendario, pickup y —cuando exista— mezcla de `ratecode`/tipo de habitación; la selección SHALL exigir la guarda de volumen y el campeón SHALL declararse por propiedad y por segmento elegible.

#### Scenario: Selección propia de ADR
- **WHEN** los folds de ADR muestran un ganador distinto del campeón de RN
- **THEN** ese ganador opera el ADR y el manifiesto declara ambos campeones
- **THEN** un modelo que gana en RN no se declara automáticamente campeón de ADR

#### Scenario: Sin exportación de tarifa
- **WHEN** no existe la fuente opcional de mezcla tarifaria
- **THEN** el modelo usa solo segmento, calendario, pickup e histórico de ADR
- **THEN** la ausencia de la fuente queda declarada en el manifiesto y no detiene la corrida

#### Scenario: Segmento sin evidencia
- **WHEN** un segmento no alcanza el mínimo de observaciones de ADR
- **THEN** opera el campeón de la propiedad con fallback de mix y el fallback queda registrado

#### Scenario: Temporada alta y feriados movibles
- **WHEN** el horizonte de ADR incluye ventanas de feriado (fin de año, Semana Santa) del calendario compartido de la corrida
- **THEN** la bolsa de candidatos de ADR incluye al menos un modelo que usa el calendario: `adr_ly_trend` (ADR del año previo alineado a la misma posición dentro de la ventana del mismo feriado, × tendencia reciente as-of) y `adr_gbm` (GBM directo con calendario, ADR del año previo y RN en libros como feature)
- **THEN** los candidatos exclusivos de ADR no entran al benchmark de Room Nights
- **THEN** ninguna feature usa ADR posterior al corte; sin año previo el candidato cae al nivel reciente con perfil de día de semana
- **THEN** la bolsa por defecto queda fijada por el A/B del 2026-12-15 (`scripts/ab_adr_calendar.py`): WMAPE de ADR en feriados 31.8% → 23.3%, control 17.9% → 14.4%

### Requirement: Banda de ADR y consistencia
El sistema SHALL generar P10/P50/P90 de ADR anclados al punto publicado y SHALL derivar la banda de revenue compuesta con la banda de RN, verificando monotonía y consistencia antes de escribir entregables.

#### Scenario: Banda monotónica
- **WHEN** se publican los percentiles de ADR
- **THEN** `p10 ≤ p50 ≤ p90` y el p50 coincide con el ADR publicado

#### Scenario: Banda compuesta de revenue
- **WHEN** se publica la banda de revenue
- **THEN** sus percentiles son el producto de los percentiles de RN y de ADR en el mismo orden
- **THEN** `RN × ADR = revenue` se verifica en el punto publicado y la diferencia se reporta

### Requirement: Puerta de publicación de ADR
El sistema SHALL mantener los campos de revenue y ADR como `null` en los entregables hasta que la ventana de verificación cumpla WMAPE de ADR < 25% y WMAPE de revenue < 20% (umbral subido desde 15% el 2026-12-15) con volumen mínimo; el incumplimiento SHALL declararse como motivo, nunca como un campo poblado engañoso.

#### Scenario: Puerta no superada
- **WHEN** el WMAPE de ADR o de revenue supera su umbral en la ventana de verificación
- **THEN** la corrida corre en modo sombra para revenue y publica los motivos y las métricas medidas en el manifiesto

#### Scenario: Puerta superada
- **WHEN** ambos WMAPE están bajo los umbrales con n suficiente
- **THEN** los campos de revenue, ADR y RevPAR se publican y el manifiesto declara la ventana y las métricas que habilitaron la publicación