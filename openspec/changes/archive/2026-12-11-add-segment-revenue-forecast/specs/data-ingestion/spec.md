## ADDED Requirements

### Requirement: Segmento de mercado y Room Revenue en las fuentes
El sistema SHALL admitir `market_segment` como dimensión de demanda y pickup y `room_revenue` como métrica monetaria de la demanda, detectándolos por rol de columna sin asumir nombres exactos; el agregado base `Property × Stay Date` SHALL conservarse como total y el sistema SHALL verificar que la suma por segmento reproduce ese total.

#### Scenario: Columnas de segmento y revenue detectadas
- **WHEN** `demand_daily` trae las columnas de segmento y de ingreso (por ejemplo `market_segment` y `room_revenue`)
- **THEN** el loader las asigna a sus roles y las conserva junto a las Room Nights
- **THEN** `pickup_by_lead` conserva también su segmento cuando la fuente lo trae

#### Scenario: Cuadre contra el total exportado
- **WHEN** la suma de los segmentos de una propiedad y fecha difiere del total exportado para esa fecha
- **THEN** el Data Quality Report registra la brecha como error con la propiedad, la fecha y la magnitud
- **THEN** la corrida no publica forecast por segmento sobre datos descuadrados

#### Scenario: Catálogo de segmentos
- **WHEN** una fuente contiene un segmento que no existe en el catálogo (`enjoy_segment`)
- **THEN** el sistema lo reporta y aplica la política configurada (incluir en el grupo `Otros` o excluirlo), dejándola declarada en el manifiesto
- **THEN** el catálogo usado queda registrado para que el forecast por segmento sea reproducible

#### Scenario: Revenue ausente
- **WHEN** `demand_daily` no trae `room_revenue` y la corrida tiene el target de revenue habilitado
- **THEN** la corrida se detiene antes de entrenar con un mensaje que identifica la columna faltante
- **WHEN** el target de revenue está deshabilitado
- **THEN** la corrida solo-RN continúa y la ausencia queda como advertencia