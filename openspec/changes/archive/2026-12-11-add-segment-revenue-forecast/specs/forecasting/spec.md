## MODIFIED Requirements

### Requirement: Target y granularidad
El sistema SHALL producir el target `Final Room Nights` a granularidad `Property × Segment × Stay Date`, con el total de la propiedad como agregado reconciliado, usando exclusivamente `capacity_daily`, `demand_daily` y `pickup_by_lead` como fuentes.

#### Scenario: Salida principal
- **WHEN** se ejecuta el forecast
- **THEN** existe un registro por propiedad, segmento y fecha de estancia con las Room Nights esperadas
- **THEN** existe además el registro de total por propiedad y fecha que reconcilia los segmentos

#### Scenario: Granularidades adicionales
- **WHEN** existen dimensiones consistentes (room type, market segment, channel) en las fuentes
- **THEN** el sistema puede evaluar granularidades adicionales sin crear granularidades artificiales
- **THEN** la granularidad base `Property × Stay Date` nunca se abandona: el segmento se agrega por debajo de ella

### Requirement: Demand-first
El sistema SHALL modelar la demanda de Room Nights como variable objetivo principal; cuando el target de revenue está habilitado, SHALL modelar Room Revenue como segundo objetivo de la misma corrida. Revenue SHALL NOT reemplazar a Room Nights como objetivo y su forecast SHALL ser consistente con el de RN publicado.

#### Scenario: Objetivo de entrenamiento
- **WHEN** se entrena cualquier candidato de demanda
- **THEN** el target es un número de Room Nights, no ingresos

#### Scenario: Segundo objetivo de revenue
- **WHEN** el target de revenue está habilitado
- **THEN** se entrena un modelo propio de Room Revenue con el mismo protocolo as-of
- **THEN** el forecast de RN, la capacidad y el piso de reservas mandan sobre el de revenue, y el ADR implícito se publica

## ADDED Requirements

### Requirement: Jerarquía por segmento con reconciliación
El sistema SHALL pronosticar en la jerarquía `Property × Segment × Stay Date` y reconciliar bottom-up al total de la propiedad: la suma de los segmentos publicados SHALL ser igual al total publicado, y cualquier brecha SHALL reportarse.

#### Scenario: Suma de segmentos igual al total
- **WHEN** se publica el forecast por segmento de una propiedad
- **THEN** la suma de los segmentos es igual al total de la propiedad en cada fecha
- **THEN** la brecha de reconciliación por fecha se reporta en el manifiesto (cero cuando el reparto es bottom-up)

#### Scenario: Capacidad compartida
- **WHEN** el total de la propiedad supera la capacidad
- **THEN** el techo se aplica al total y el reparto por segmento respeta la suma resultante
- **THEN** ningún segmento recibe capacidad propia que multiplique la capacidad física

#### Scenario: Piso de reservas
- **WHEN** el total tiene reservas en libros
- **THEN** el total publicado nunca queda bajo el piso y los segmentos se reparten respetando su on-the-books
- **THEN** el ordenamiento de segmentos por demanda no se invierte por el reparto

#### Scenario: Segmento sin evidencia propia
- **WHEN** un segmento no acumula folds suficientes para una selección propia
- **THEN** se opera con el modelo de la propiedad y el reparto por mix, y el fallback queda registrado en el manifiesto

### Requirement: Room Revenue como segundo target
El sistema SHALL pronosticar Room Revenue con selección de campeón propia, banda P10/P50/P90 anclada a su punto publicado y ADR implícito (`revenue / RN`), manteniendo la consistencia con el forecast de Room Nights.

#### Scenario: Selección por target
- **WHEN** el campeón de RN de una propiedad difiere del campeón de revenue
- **THEN** cada target opera su propio campeón y el manifiesto declara ambos
- **THEN** un modelo que gana en RN no se declara automáticamente campeón de revenue

#### Scenario: Banda de revenue
- **WHEN** se publican los percentiles de revenue
- **THEN** p10 ≤ p50 ≤ p90 y el p50 coincide con el revenue publicado
- **THEN** la banda no se recorta a la capacidad física (la capacidad limita RN, no el ingreso) pero su punto sí refleja el techo de RN aplicado

#### Scenario: ADR implícito
- **WHEN** se publica ADR
- **THEN** ADR = revenue publicado / RN publicado y es nulo cuando RN = 0
- **THEN** la inconsistencia entre ambos puntos se detecta y se reporta antes de publicar