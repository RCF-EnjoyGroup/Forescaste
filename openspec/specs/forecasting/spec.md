# forecasting Specification

## Purpose

Define la estrategia de forecasting del motor: candidatos champion/challenger, jerarquía propiedad/portafolio, horizonte configurable, restricción de capacidad, ocupación implícita e intervalos de incertidumbre.

## Requirements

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


### Requirement: Champion/challenger con candidatos obligatorios
El sistema SHALL evaluar como mínimo: Seasonal Naive (baseline obligatorio), Pickup Curve basado en `Current Bookings + Expected Remaining Pickup` (baseline obligatorio), ETS, SARIMAX, LightGBM, XGBoost y CatBoost; el campeón resultante SHALL ser el modelo que genera el forecast de la corrida. Cuando el campeón es un modelo ML con rollout recursivo y el auto-diagnóstico detecta colapso del rollout a largo lead, el sistema SHALL elegir el reemplazo de los leads largos por evidencia: el candidato con mejor `wmape_long` en los folds de esa propiedad, y solo cuando sea materialmente mejor que el propio campeón; sin esa evidencia el campeón conserva su rollout completo. Cuando el reemplazo elegido es un modelo sin patrón semanal a largo horizonte (SARIMAX/ETS), el segmento empalmado SHALL combinar el nivel del candidato con el perfil DOW de la propiedad calculado as-of de su historia reciente.

#### Scenario: Baselines presentes
- **WHEN** se ejecuta el benchmark de modelos
- **THEN** Seasonal Naive y Pickup Curve están incluidos y sus métricas se reportan
- **THEN** un modelo complejo solo se declara superior si supera consistentemente a los baselines
- **THEN** Seasonal Naive usa la media de las últimas K ocurrencias del mismo día de semana (no una única observación): el benchmark solo es creíble si ganarle al baseline cuesta algo

#### Scenario: Selección de campeón
- **WHEN** termina la evaluación de candidatos
- **THEN** el campeón se elige con evidencia out-of-sample considerando WMAPE, MAPE, Bias, MAE y estabilidad en ventanas de validación
- **THEN** un modelo con menor error pero bias sistemático fuerte no se declara automáticamente campeón

#### Scenario: El campeón opera el forecast
- **WHEN** el benchmark de una corrida selecciona un campeón
- **THEN** el forecast de esa corrida lo genera el modelo campeón (sin modelo de producción fijado en el código)
- **THEN** el manifiesto, la tabla de forecast y el dataset Power BI declaran el mismo campeón que el benchmark
- **THEN** ningún entregable de la misma corrida declara un campeón distinto de otro

#### Scenario: El campeón opera la evaluación de la corrida futura
- **WHEN** la corrida es futura y las métricas provienen de un backtest sobre la ventana anterior al corte
- **THEN** esa ventana es operada por el campeón seleccionado as-of al inicio de la ventana de backtest, con el mismo pipeline de producción (fit/predict/blend) del forecast
- **THEN** la selección usada se calcula con folds que terminan ANTES de la ventana evaluada (sin ventaja retrospectiva)
- **THEN** las métricas evalúan el forecast publicado: piso de reservas y techo de capacidad aplicados antes de medir
- **THEN** el manifiesto declara los modelos que operaron la evaluación (`eval_model_by_property`)

#### Scenario: Campeón GBM con blend por lead
- **WHEN** el campeón de una propiedad es un modelo ML con rollout recursivo y el auto-diagnóstico detecta colapso del rollout a largo lead
- **THEN** las fechas con lead ≤ 30 usan la predicción del campeón ML (captura el patrón de corto plazo)
- **THEN** las fechas con lead > 30 usan la predicción del candidato con mejor `wmape_long` en los folds de esa propiedad — que puede ser cualquier candidato del tablero, no un modelo fijado — siempre que sea materialmente mejor que el propio campeón
- **THEN** el manifiesto declara qué propiedades operan con blend, el modelo largo elegido y la evidencia numérica de la elección

#### Scenario: Reemplazo plano con perfil DOW
- **WHEN** el reemplazo largo elegido es un modelo stats cuyo forecast a largo horizonte es plano (sin patrón semanal)
- **THEN** el segmento empalmado combina el NIVEL del candidato con el PERFIL DOW de la propiedad (media por día-de-semana de su historia reciente ≤ corte, normalizada)
- **THEN** el patrón se calcula solo con historia as-of: sin leer reales posteriores al corte
- **THEN** con historia insuficiente para un perfil estable, el segmento queda plano y el manifiesto lo declara

#### Scenario: Colapso del rollout sin reemplazo mejor
- **WHEN** el rollout del campeón ML colapsa Y ningún candidato supera materialmente el `wmape_long` del propio campeón
- **THEN** el campeón conserva su rollout completo en todo el horizonte (el colapso distribucional no es un problema de precisión)
- **THEN** el manifiesto declara el colapso detectado y la decisión de retener al campeón con su evidencia

#### Scenario: Sin evidencia de folds no hay reemplazo
- **WHEN** la corrida no dispone de fold metrics con `wmape_long` por propiedad
- **THEN** el colapso del rollout se registra pero NO se reemplaza ningún tramo del horizonte

#### Scenario: Modelo operativo identificable
- **WHEN** se consume cualquier entregable de forecast
- **THEN** el modelo que lo generó queda identificado por nombre y versión consistentes con el benchmark de la corrida


#### Scenario: Ajuste por ritmo de reservas de la curva de pickup (knob)
- **WHEN** `pickup_curve.pace_adjustment.enabled` está activo
- **THEN** el pickup restante a leads ≥ `min_lead` se escala por el ratio on-the-books al corte / on-the-books a la misma anticipación del año previo (corte − 364 días, ventana `window`), encogido por `weight` y acotado por `clip`, usando solo snapshots ≤ corte
- **THEN** los libros y el cold start no se tocan, y sin evidencia del año previo (`min_otb_ly`) el factor es 1.0
- **THEN** con el knob apagado la curva es bit a bit la actual
- **THEN** el default OFF queda fijado por el A/B walk-forward del 2026-12-15 (`scripts/ab_pickup_pace.py`): WMAPE leads ≥ 30 de 18.70% a 19.09%, las 4 propiedades medibles empeoran y fallan C1–C3

### Requirement: Selección distinta por propiedad
El sistema SHALL permitir que cada propiedad tenga su propio modelo ganador cuando la evidencia estadística lo justifique, y SHALL operar la selección resultante.

#### Scenario: Modelos diferentes por propiedad
- **WHEN** la validación out-of-sample muestra que propiedad A gana con LightGBM, B con Pickup Curve y C con Seasonal Naive
- **THEN** el sistema selecciona y opera el modelo ganador por propiedad
- **THEN** la selección por propiedad no degrada la métrica agregada del portafolio

#### Scenario: Folds por propiedad
- **WHEN** se evalúa la selección por propiedad
- **THEN** los folds se calculan sobre series por propiedad, no solo sobre la serie agregada del portafolio

#### Scenario: Evidencia insuficiente por propiedad
- **WHEN** una propiedad no acumula folds suficientes para una selección propia fiable
- **THEN** esa propiedad se opera con el campeón global y la fallback queda registrada en el manifiesto

#### Scenario: Override exige margen de materialidad
- **WHEN** el ganador local de una propiedad no es el campeón global
- **THEN** solo desplaza al campeón global si lo supera por el margen de materialidad configurado (default 10% relativo del score compuesto en esa propiedad; evidencia del notebook de validación de selección del 13-nov: con 5% el caso FIESTA 11→12-nov cruzó el umbral con ventaja dentro del ruido muestral y el cambio costó +3.7 pp de WMAPE realizado)
- **THEN** dentro del margen la propiedad retiene al campeón global y la retención queda documentada en el fallback con los scores


### Requirement: Restricción de capacidad física
El sistema SHALL garantizar que el forecast final nunca supere la capacidad disponible; la capacidad es una restricción operacional del resultado, no solo una variable predictiva.

#### Scenario: Aplicación del techo
- **WHEN** el forecast estadístico/ML supera la capacidad para una fecha
- **THEN** `final_forecast = min(raw_forecast, capacity)`
- **THEN** se conservan por separado `raw_forecast`, `capacity` y `final_forecast`

#### Scenario: Alerta de violación
- **WHEN** `raw_forecast > capacity`
- **THEN** el sistema emite una alerta de constraint violation antes de aplicar el cap


### Requirement: Ocupación implícita
El sistema SHALL calcular `Forecast Occupancy = Forecast RN / Capacity` respetando `0% <= Occupancy <= 100%`.

#### Scenario: Ocupación válida
- **WHEN** se reporta el forecast
- **THEN** la ocupación implícita está dentro del rango 0–100% para cada propiedad y fecha


### Requirement: Jerarquía de forecast
El sistema SHALL generar forecast a nivel propiedad (`Property × Stay Date`) y a nivel portafolio (`All Properties × Stay Date`), reconciliando el portafolio con los forecasts individuales.

#### Scenario: Reconciliación
- **WHEN** existen forecasts por propiedad y un forecast de portafolio
- **THEN** el portafolio se reconcilia con la suma de propiedades
- **THEN** cualquier brecha entre ambos se reporta explícitamente


### Requirement: Horizonte configurable
El sistema SHALL soportar horizontes de 30, 60 y 90 días de forma inicial, configurables por variable (por ejemplo `FORECAST_HORIZON = 90`).

#### Scenario: Cambio de horizonte
- **WHEN** se cambia la configuración de horizonte
- **THEN** el pipeline genera forecasts hasta esa ventana sin modificar código


### Requirement: Intervalos de incertidumbre
El sistema SHALL generar P10, P50 y P90 (o lower/forecast/upper) siempre que el modelo lo permita, siendo el P50 el forecast principal; la banda SHALL anclarse al forecast publicado, calibrarse por (propiedad, banda de lead) con los residuos del forecast operativo y respetar el techo de capacidad. La amplitud de la banda SHALL reflejar la escala de error de cada propiedad — no la del portafolio agregado.

#### Scenario: Publicación de percentiles
- **WHEN** el modelo soporta intervalos
- **THEN** la salida incluye p10, p50 y p90 por propiedad y fecha
- **THEN** el p10 <= p50 <= p90 en todos los registros

#### Scenario: P50 coherente con el forecast publicado
- **WHEN** el forecast final fue restringido por capacidad o transformado después de la predicción
- **THEN** el p50 coincide con el forecast publicado en todos los registros
- **THEN** la banda queda anclada al punto publicado, no a la predicción previa a la restricción

#### Scenario: Banda respeta la capacidad
- **WHEN** el p90 excede la capacidad disponible de una fecha
- **THEN** la banda se restringe a la capacidad y la restricción queda registrada

#### Scenario: Calibración por lead
- **WHEN** se publican bandas para un rango de anticipaciones
- **THEN** la amplitud de la banda refleja el error empírico por (propiedad, banda de lead): una propiedad pequeña no hereda la escala de error del portafolio ni viceversa (la banda de un lead 60-89 tampoco hereda la escala de leads 1-30)
- **THEN** los residuos usados son los del forecast operativo (campeón con su blend y su patrón), no los de los candidatos puros
- **THEN** una celda (propiedad, banda) con menos residuos que el mínimo cae a la escalera documentada: pool de la propiedad, luego pool de la banda, luego global

#### Scenario: Origen de los residuos declarado
- **WHEN** se publican bandas
- **THEN** el origen de los residuos usados se reporta de forma veraz (residuos del forecast operativo en folds, revisiones del backtest o fuente sintética etiquetada como tal)

#### Scenario: Calibración conformal (cuantiles completos)
- **WHEN** los residuos de una celda tienen sesgo o asimetría (mediana ≠ 0)
- **THEN** los desplazamientos de la banda son los cuantiles completos del residuo (−q90, −q10): la banda contiene el 80% nominal de la muestra de calibración por construcción, sesgo incluido
- **THEN** el sesgo sistemático se corrige en el PUNTO (corrección de bias por propiedad × banda), no ignorándolo en la banda

#### Scenario: Cuantiles ponderados por recencia (opcional)
- **WHEN** `monitoring.interval_recency_decay < 1.0`
- **THEN** los residuos de folds recientes dominan los cuantiles de la banda (peso `decay^(edad del fold)`) — la banda sigue al régimen vigente en vez de promediar el año previo; los pools de la escalera preservan los pesos
- **WHEN** el valor es 1.0 (default, definido por A/B del 22-oct: la recencia no superó al baseline en desviación media de cobertura)
- **THEN** la ponderación es uniforme (comportamiento clásico)

#### Scenario: Contrato monótono ante sesgo extremo
- **WHEN** más del 90% de los residuos de una celda comparten signo y la banda honesta quedaría a un lado del punto
- **THEN** la banda se proyecta al contrato p10 <= p50 <= p90 y la proyección queda documentada

#### Scenario: Corrección de bias del punto por (propiedad, banda)
- **WHEN** los folds del forecast operativo documentan sesgo sistemático en una celda (p. ej. sobre-pronóstico a leads 60-90)
- **THEN** el punto publicado se corrige multiplicativamente con shrinkage por tamaño de muestra y clip documentado, ANTES del piso de reservas y el techo de capacidad
- **THEN** celdas con menos observaciones que el mínimo y correcciones inmateriales no se tocan
- **THEN** el factor aplicado viaja en el dataset publicado (`bias_correction_factor`) y el detalle por celda en el manifiesto

#### Scenario: Rabillo largo agrupado bajo knob (pool_long_tail)
- **WHEN** `monitoring.bias_correction.pool_long_tail` está activo
- **THEN** las bandas `60-89` y `90+` comparten UNA celda de estimación `(propiedad, "60+")`, porque con 4 folds × 90d de horizonte el lead 90 produce 4 observaciones por propiedad — siempre bajo `min_obs` — y su sesgo queda sin corregir por construcción (medido en `real-20261111-0842`: las 6 celdas `90+` bloqueadas con `n<20 o sin reales` y bias +16.9% en el backtest)
- **THEN** los gates de la celda (consistencia de signo entre folds, `min_obs`, shrinkage por muestra, clip `max_rel`) operan sobre la celda agrupada (~124 observaciones)
- **THEN** la composición es `celda agrupada → celda propia de la banda → 1.0`: una celda agrupada bloqueada por signos opuestos entre bandas NO borra una corrección que la banda canónica ya tenía
- **THEN** el factor se publica EXPANDIDO a las bandas canónicas — el dataset publicado (`bias_correction_factor`), los residuos de banda, el dataset Power BI y la cuadrícula del manifiesto mantienen su forma; cada celda del rabillo declara además `cal_band`, `cal_n_obs`, `cal_rel_bias`, `cal_consistency`, `cal_factor`, `cal_applied`, `cal_reason` y `source` (`pool`/`band`/`none`) para auditar la agregación
- **THEN** con `pool_long_tail: false` la estimación es bit a bit la actual (una celda por banda canónica)
- **THEN** con `seasonal_cells` activo, las celdas estacionales del rabillo se estiman sobre `(propiedad, "60+", temporada)` y la escalera hereda el factor compuesto de la banda canónica
- **THEN** el default quedó fijado por el A/B del 2026-11-12 (`scripts/ab_bias_tail_pool.py`, 2 corridas de verificación con mismo corte y estado de registro): WMAPE global 11.89%→11.87%, WMAPE 60-89 12.39%→12.35%, |bias| 60-89 sin empeorar en ninguna propiedad, cobertura 4/6 fuera de ±7.5pp en ambos brazos, y 2 celdas `90+` corregidas por primera vez (LIREL ×1.0734, SJOSL ×0.915); la primera pasada sin el fallback de composición falló tres criterios al restar la corrección de FIESTA

#### Scenario: Calibración estacional bajo knob (default OFF)
- **WHEN** `bias_correction.seasonal_cells` está activo
- **THEN** la amplitud de la banda y la corrección de bias del punto se estiman por (propiedad, banda de lead, temporada del stay), usando la MISMA definición de temporada del desglose de estacionalidad (high/shoulder/low) — dimensión conocible a-priori por calendario, sin lookahead
- **THEN** una celda estacional sin evidencia suficiente cae a la celda (propiedad, banda) o a la escalera documentada — cada fallback queda registrado
- **THEN** con `seasonal_cells: false` (default) el sistema calibra exactamente como antes y las bandas son bit a bit idénticas
- **THEN** el default OFF quedó fijado por el A/B del 2026-10-30: activado, la cobertura del horizonte empeoró (FIESTA 42.2%→23.3%, CORIN −12.2pp) — el sesgo del horizonte era drift de nivel YoY, no bias estacional recurrente, y la calibración del año previo corrigió en dirección contraria

#### Scenario: Capa apagable (kill-switch)
- **WHEN** `monitoring.bias_correction.enabled: false`
- **THEN** no se estiman ni aplican factores: el punto publicado es el del modelo sin corrección y las bandas calibran ese pipeline
- **THEN** el manifiesto publica `bias_correction: {enabled: false}` — la capa jamás se desactiva en silencio
- **THEN** con `enabled: true` (default) el sistema se comporta exactamente como antes
- **THEN** el A/B de 3 brazos del 2026-11-05 decidió MANTENER el default ON: apagar la capa empeora SJOSL (sesgo +17.1%→+21.8%, wmape 43.6→45.4) — en SJOSL la capa ayuda; la mejora de MARINA sin capa quedó confundida por un cambio de modelo de la histéresis del registro

#### Scenario: Evidencia ponderada por recencia de folds
- **WHEN** `monitoring.bias_correction.fold_recency_decay < 1.0`
- **THEN** cada fold pesa `decay^(edad del fold)` en el bias relativo de la celda y en la votación de consistencia de signo — el régimen reciente domina sin anular la evidencia vieja
- **THEN** `min_obs` sigue contando observaciones crudas; shrinkage y clip no cambian
- **THEN** con `fold_recency_decay: 1.0` (default) el estimador es bit a bit el actual
- **THEN** en el A/B del 2026-11-05 la variante 0.7 no dañó a nadie (SJOSL idéntico, resto mejor-o-igual) pero no cumplió la mejora estricta — queda como knob documentado para re-visita

#### Scenario: Calibración de banda por propiedad bajo knob (default OFF)
- **WHEN** `monitoring.interval_calibration.enabled` está activo
- **THEN** cada banda publicada (propiedad, semiancho P10–P90) se calibra con un factor multiplicativo aprendido entre corridas (registro: cobertura observada vs nominal), con shrink hacia 1.0 por pocas observaciones y clip [0.6, 1.5]
- **THEN** el factor por propiedad y la cobertura observada viajan en el manifiesto; `config.yaml` actúa como override del valor aprendido
- **THEN** con `enabled: false` (default) la banda es idéntica a la construcción conformal actual
- **THEN** el default OFF quedó fijado por el A/B de replay del 2026-11-09 (4 corridas reales, brazos OFF/shrink 10/30/90): llevar cada propiedad al 80% nominal EMPEORA la cobertura global (78.1% control vs 74.2–77.6%) porque dos propiedades ya sobre-cubren 93–96% — el target correcto sería global o con costo asimétrico, y queda anotado como revisita futura; el aprendizaje del factor k quedó validado contra medición independiente

#### Scenario: Cobertura de banda monitoreada
- **WHEN** la cobertura empírica de una propiedad se desvía más de 7.5 puntos del nominal con n suficiente
- **THEN** el monitoreo emite una alerta de banda mal calibrada por propiedad

#### Scenario: Modelo sin intervalos nativos
- **WHEN** un candidato no puede producir percentiles
- **THEN** el sistema lo indica en la salida y documenta el método alternativo usado o la ausencia de intervalos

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
