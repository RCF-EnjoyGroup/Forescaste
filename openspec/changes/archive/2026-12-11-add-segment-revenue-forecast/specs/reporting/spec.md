## MODIFIED Requirements

### Requirement: Tabla final de forecast
El sistema SHALL generar una tabla de salida con al menos: `property`, `market_segment`, `stay_date`, `forecast_date`, `lead_days`, `current_booked_rn`, `capacity`, `raw_forecast_rn`, `final_forecast_rn`, `p10_forecast`, `p50_forecast`, `p90_forecast`, `raw_forecast_revenue`, `final_forecast_revenue`, `p10_revenue`, `p50_revenue`, `p90_revenue`, `adr_forecast`, `model_name`, `model_version`, `revenue_model_name`, `revenue_model_version` y `forecast_run_timestamp`.

#### Scenario: Columnas obligatorias
- **WHEN** se ejecuta el forecast
- **THEN** la tabla de salida contiene todas las columnas obligatorias con valores poblados; las de revenue son nulas solo cuando el target está deshabilitado y el manifiesto lo declara

#### Scenario: Fila de total por propiedad
- **WHEN** la tabla incluye el desglose por segmento
- **THEN** la fila de total (segmento `ALL`) reconcilia la suma de segmentos y se distingue explícitamente del desglose

#### Scenario: Columnas extendidas
- **WHEN** la información lo permite
- **THEN** la salida agrega `historical_same_day_rn`, `expected_pickup_rn`, `pickup_rate`, `forecast_occupancy`, `forecast_bias`, `confidence_level`, `segment_rn_share` y `revenue_bias`

### Requirement: Dataset listo para Power BI
El sistema SHALL producir un dataset preparado para Power BI que permita analizar forecast (Forecast RN, Actual RN, Variance, Variance %, Occupancy, Capacity, Forecast Revenue, Actual Revenue, Variance Revenue, ADR, RevPAR), accuracy (MAPE, WMAPE, MAE, RMSE, Bias para RN y revenue), pickup (Current RN, Expected Pickup, Pickup %, Lead Time), segmento (mix RN, mix revenue, modelo operante) y modelo (Champion, Challenger, Model version por target); el desglose de accuracy SHALL incluir las dimensiones propiedad y segmento y el área de modelo SHALL ser coherente con el benchmark de la corrida.

#### Scenario: Cargas del dashboard
- **WHEN** el dataset se carga en Power BI
- **THEN** cada una de las áreas (forecast, accuracy, pickup, segmento, modelo) es analizable con sus campos

#### Scenario: Variance
- **WHEN** existen forecast y Actual para la misma propiedad/fecha
- **THEN** el dataset expone la diferencia absoluta y porcentual entre ambos, para RN y para revenue

#### Scenario: Accuracy por propiedad en Power BI
- **WHEN** la corrida evalúa múltiples propiedades
- **THEN** el dataset Power BI incluye el desglose de accuracy por propiedad además del desglose por banda de lead

#### Scenario: Accuracy por segmento en Power BI
- **WHEN** la corrida publica desglose por segmento
- **THEN** el dataset lo expone con la misma guarda de volumen del reporte y la etiqueta `Otros`

#### Scenario: Coherencia del campeón en el dataset
- **WHEN** el área de modelo del dataset Power BI declara el campeón
- **THEN** coincide con el campeón del benchmark y del manifiesto de la misma corrida, para cada target

### Requirement: KPIs ejecutivos
El sistema SHALL producir como mínimo: Forecast Room Nights, Forecast Occupancy, Forecast Accuracy (WMAPE y MAPE), Forecast Bias, Expected Pickup, Capacity Utilization, Forecast vs Previous Forecast, Forecast Room Revenue, ADR y RevPAR; un KPI sin dato disponible SHALL serializarse como `null`.

#### Scenario: Tablero de KPIs
- **WHEN** se ejecuta una corrida de forecast
- **THEN** los diez KPIs están calculados y disponibles para reporte (los de revenue como `null` si el target está deshabilitado)

#### Scenario: KPI sin dato disponible
- **WHEN** un KPI no tiene datos suficientes para calcularse (por ejemplo, no existe una corrida previa comparable)
- **THEN** se serializa como `null` con el motivo documentado, nunca como `NaN`

#### Scenario: Métricas en escala legible
- **WHEN** el reporte visual muestra WMAPE, sesgo, MAPE, n_obs o KPIs de accuracy
- **THEN** WMAPE y sesgo se muestran como porcentaje (se guardan como fracción), MAPE como porcentaje, n_obs y exclusiones como conteos enteros, y los valores inexistentes (NaN) como "—" coherente con el N/D del panel
- **THEN** una nota de auditoría explica la escala de cada métrica

#### Scenario: Excel de vintages con selección operativa anclada
- **WHEN** el reporte mensual de vintajes reconstruye la proyección de cada corte (día 15)
- **THEN** el mapa de modelos por propiedad sale del registro entre corridas (modo `futuro` con `cutoff <= corte`, la selección operativa vigente a esa fecha — memoria por línea, openspec 2026-11-10-registry-mode-memory)
- **THEN** los cortes previos al motor usan el registro futuro más antiguo disponible y la ausencia de registro cae al snapshot histórico — en ambos casos la fuente queda declarada
- **THEN** la hoja de lectura lleva el sello de versión: fecha de generación, fecha de data usada, regla de selección aplicada y mapa de modelos por propiedad, de modo que dos archivos de fechas distintas sean comparables sin adivinar

#### Scenario: Comparativa real-vs-forecast nunca silenciosa
- **WHEN** la corrida es de verificación y su ventana evaluada tiene reales, pero la unión con el horizonte publicado no produce coincidencias
- **THEN** las tarjetas "Forecast vs Real" y "Dispersión" se renderizan con el MOTIVO explícito de la indisponibilidad (p. ej. "la unión de reales con el horizonte publicado no encontró coincidencias — revisar alineación de claves")
- **THEN** solo cuando genuinamente no hay reales (corrida futura: el horizonte aún no existe) las tarjetas se omiten, que es el comportamiento documentado

## ADDED Requirements

### Requirement: Vista HTML de segmento y revenue
El reporte HTML SHALL incluir la vista de segmento y revenue: mix de RN y revenue por segmento, forecast de revenue con su banda, ADR implícito y accuracy por segmento con su modelo operante. La sección SHALL ser defensiva ante datos ausentes y jamás romper la corrida.

#### Scenario: Mix por segmento
- **WHEN** la corrida produce desglose por segmento
- **THEN** el reporte muestra la participación de cada segmento en RN y en revenue, con una guía plegable de lectura

#### Scenario: Revenue por propiedad
- **WHEN** el target de revenue está habilitado
- **THEN** el reporte muestra por propiedad el revenue P50 con banda P10/P90 y el ADR implícito
- **THEN** el techo de capacidad se marca solo en las gráficas de RN

#### Scenario: Datos ausentes
- **WHEN** falta el desglose por segmento o el target de revenue está deshabilitado
- **THEN** la sección se omite con un mensaje y la corrida no falla