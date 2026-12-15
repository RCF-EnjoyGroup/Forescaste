## 1. Contrato de datos y carga

- [x] 1.1 Actualizar `README_SISTEMAS.md` con las queries que agregan `market_segment` a demanda y pickup (LEFT JOIN a `enjoy_segment`) y documentar que `room_revenue` ya viaja en la exportación; verificar que el contrato lista las columnas exactas esperadas por archivo.
- [x] 1.2 Agregar los roles de columna `segment` y `revenue` en `src/data/schema.py` (hints en `config.yaml`) manteniendo la detección por rol; verificar con tests de esquema con y sin las columnas nuevas.
- [x] 1.3 Validar el cuadre segmento→total en la ingesta: sumar segmentos por propiedad/fecha vs el total exportado y reportar la brecha como error en el Data Quality Report; verificar con un CSV de prueba descuadrado.
- [x] 1.4 Implementar el segmento implícito `ALL` cuando la fuente no trae segmento y el modo solo-RN cuando falta revenue; verificar que una corrida con fuentes viejas reproduce la salida actual.
- [x] 1.5 Registrar el catálogo de segmentos usado (política para desconocidos: `Otros` o exclusión) en el manifiesto; verificar que el catálogo aparece y es reproducible entre corridas.

## 2. Features y anti-leakage

- [x] 2.1 Agregar features de mix por segmento (participación en RN) con ventana de recencia as-of; verificar que no leen reales posteriores al corte con el test de leakage existente.
- [x] 2.2 Agregar lags/rolling del segmento y pickup esperado por segmento y banda de lead; verificar el fallback declarado a features de la propiedad para segmentos con historia insuficiente.
- [x] 2.3 Calcular ADR (`room_revenue / RN`) con nulo para RN = 0 y lags que saltan esa observación; verificar que no se producen infinitos ni divisiones por cero.

## 3. Forecast de Room Nights por segmento

- [x] 3.1 Extender el pipeline de forecast para operar `Property × Segment × Stay Date` conservando la fila de total por propiedad; verificar que sin segmentos la salida es idéntica a la actual.
- [x] 3.2 Implementar el benchmark por segmento con folds propios solo para segmentos que superan el mínimo de observaciones; verificar que los segmentos chicos caen al campeón de la propiedad con reparto por mix y fallback declarado.
- [x] 3.3 Implementar la reconciliación total↔segmentos con ajuste multiplicativo acotado, piso de reservas por segmento y techo de capacidad compartido; verificar que la suma de segmentos iguala el total y que la brecha pre-ajuste queda en el manifiesto.
- [x] 3.4 Publicar la fila `ALL` explícita y la participación `segment_rn_share`; verificar que un consumidor que suma la tabla sin filtrar detecta el doble conteo por la fila total documentada.

## 4. Room Revenue como segundo target

- [x] 4.1 Incorporar `room_revenue` como target del pipeline con el mismo protocolo as-of, piso/techo de RN aplicado al punto y benchmark propio; verificar con un test end-to-end de revenue en una propiedad sintética.
- [x] 4.2 Implementar la selección de campeón por target (RN y revenue) por propiedad y por segmento elegible; verificar que un campeón distinto por target se declara en el manifiesto.
- [x] 4.3 Generar la banda P10/P50/P90 de revenue anclada a su punto (sin recorte a capacidad) y la corrección de bias si aplica; verificar monotonía p10 ≤ p50 ≤ p90 y p50 = punto publicado.
- [x] 4.4 Publicar ADR implícito y la métrica de consistencia `RN × ADR ≈ revenue` antes de escribir entregables; verificar que una inconsistencia intencional detiene o reporta la corrida.

## 5. Evaluación y backtesting

- [x] 5.1 Calcular MAPE/WMAPE/MAE/RMSE/Bias sobre revenue y ADR (ADR solo con RN > 0) reutilizando `src/evaluation/metrics.py`; verificar con un caso de actual = 0 excluido de MAPE.
- [x] 5.2 Agregar el desglose de accuracy por segmento con guarda de volumen y grupo `Otros`; verificar que segmentos bajo el umbral no publican métrica individual.
- [x] 5.3 Extender el backtest de snapshots para producir y evaluar revenue y segmento por lead; verificar que no usa datos posteriores al corte y que declara segmentos no evaluables.

## 6. Reporting y entregables

- [x] 6.1 Extender la tabla final de forecast con `market_segment`, columnas de revenue y ADR, manteniendo las existentes; verificar el contrato de columnas obligatorias y nulas con revenue deshabilitado.
- [x] 6.2 Extender el dataset Power BI con la dimensión segmento (mix RN/revenue) y el área de revenue/ADR/RevPAR; verificar que cada área es analizable y que la fila `ALL` está documentada.
- [x] 6.3 Agregar los KPIs Forecast Room Revenue, ADR y RevPAR con serialización `null` cuando no hay dato; verificar que los siete KPIs previos siguen calculándose.
- [x] 6.4 Agregar la sección HTML de segmento y revenue (mix, revenue con banda, ADR, accuracy por segmento) con guías de lectura y manejo defensivo de datos ausentes; verificar que una corrida sin revenue no falla y omite la sección con mensaje.

## 7. Monitoreo, manifiesto y registro

- [x] 7.1 Extender el manifiesto con catálogo, campeones por target y segmento, fuente de banda de revenue, brecha de reconciliación y fallbacks; verificar lectura retrocompatible de un manifiesto anterior.
- [x] 7.2 Extender el registro append-only con métricas de revenue y por segmento; verificar que un registro previo sin los campos nuevos se lee con defaults y no rompe la corrida.
- [x] 7.3 Agregar drift por segmento (mix/precisión) y drift de revenue con guardas de volumen; verificar que un segmento bajo el mínimo se declara no evaluable sin alerta inventada.

## 8. Integración y activación

- [x] 8.1 Agregar los knobs de `segments` y `revenue` en `config.yaml` (enabled, mínimos de volumen, agrupamiento, clip de reconciliación, candidatos) con defaults conservadores; verificar que apagados reproducen la corrida actual.
- [x] 8.2 Ejecutar una corrida real en modo sombra (segmentos calculados y reportados, no publicados) y verificar la brecha de reconciliación y el costo de cómputo contra la corrida actual.
- [x] 8.3 Ejecutar el A/B de precisión por segmento y de revenue, fijar los umbrales y documentar la decisión (encender, ajustar o apagar) en el manifiesto y la KB del proyecto.
- [x] 8.4 Verificar la suite completa de tests y el gate de calidad de datos con las fuentes nuevas antes de publicar.