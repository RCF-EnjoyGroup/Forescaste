## 1. Contrato de datos y configuración

- [x] 1.1 Documentar en `README_SISTEMAS.md` la exportación opcional de mezcla tarifaria (`ratecode`/tipo de habitación) por propiedad, fecha y segmento; verificar que el contrato declara ruta, columnas y política para ratecodes sin mapeo.
- [x] 1.2 Agregar el rol de tarifa y los knobs de ADR/puerta en `src/data/schema.py`, `src/config.py` y `config.yaml` (`adr.enabled`, `adr.publish`, umbrales `adr_wmape`, `revenue_wmape`, `min_obs`, ruta de la fuente); verificar que sin la fuente la corrida continúa y lo declara.

## 2. Features y anti-leakage de ADR

- [x] 2.1 Implementar lags/rolling de ADR por propiedad y segmento con alineación calendario y exclusión del target de la propia fila; verificar con la suite de leakage existente.
- [x] 2.2 Implementar features de mix de ingreso por segmento y, si existe, de ratecode/tipo de habitación con fallback y atribución por propiedad; verificar que un segmento sin tarifa se declara y no se descarta.
- [x] 2.3 Verificar que RN = 0 produce ADR nulo, sin infinitos ni desplazamiento de lags.

## 3. Modelo de ADR y banda

- [x] 3.1 Agregar el target de ADR al benchmark con candidatos propios y selección por propiedad/segmento con guarda de volumen; verificar que un campeón distinto de RN queda declarado en el manifiesto.
- [x] 3.2 Construir la banda P10/P50/P90 de ADR anclada a su punto y la banda de revenue como producto ordenado de bandas RN × ADR; verificar monotonía, p50 = punto e identidad `RN × ADR = revenue`.
- [x] 3.3 Componer `final_forecast_revenue = RN publicado × ADR modelado` y verificar que la jerarquía por segmento reconcilia RN y revenue al total de la propiedad.

## 4. Evaluación, puerta y backtest

- [x] 4.1 Calcular y publicar MAPE/WMAPE/MAE/RMSE/Bias de ADR y revenue por propiedad, segmento y global, con ADR solo donde RN > 0; verificar la guarda de denominador y de volumen.
- [x] 4.2 Implementar la puerta de publicación (WMAPE ADR < 25%, revenue < 15%, n mínimo) con decisión y motivos en el accuracy report y el manifiesto; verificar que sin puerta los campos quedan `null` con la razón.
- [x] 4.3 Extender el backtest T-90..T-1 con ADR modelado por corte y exclusiones declaradas; verificar que ningún corte usa datos posteriores y que la serie de revisiones existe.

## 5. Reporting y monitoreo

- [x] 5.1 Poblar columnas de revenue/ADR y KPIs solo si la puerta está superada; verificar que en sombra los campos son `null` y el HTML omite la sección con mensaje.
- [x] 5.2 Declarar en el dataset Power BI el campeón de ADR y el mix de revenue por segmento; verificar que la suma de segmentos reconcilia con el total.
- [x] 5.3 Extender manifiesto, registro y drift con campeón/métricas de ADR, fuente de tarifa y guarda de volumen; verificar lectura retrocompatible de un registro anterior y alerta de mix con segmento no evaluable.

## 6. Validación y activación

- [x] 6.1 Ejecutar suite completa y gate de calidad con las fuentes reales; verificar 0 errores y 0 hallazgos de leakage.
- [x] 6.2 Correr en sombra (`--revenue`, `adr.publish: false`) sobre la ventana de verificación y medir WMAPE de ADR/revenue, brecha de reconciliación y costo; verificar que la puerta decide con evidencia real.
- [x] 6.3 Si la puerta no se supera, documentar la métrica fallida y repetir con la exportación de tarifa; si se supera, documentar la decisión, activar publicación y actualizar `README_SISTEMAS.md`.

- [x] 6.4 (2026-12-15) Encender RR/ADR por defecto en `config.yaml` y corregir la puerta en `--futuro`: el backtest inyectado no trae revenue y `compute_metrics` abortaba la corrida («sin observaciones válidas»). La puerta hereda la última verificación `real` del registro (`_inherited_revenue_gate`) y las métricas de revenue usan `_safe_revenue_metrics`; `tests/test_futuro_revenue_gate.py` (6 casos) y `test_config_adr_defaults` actualizado a `enabled: true`.
- [x] 6.5 (2026-12-15) Umbral de la puerta de revenue de 15% a 20% (`adr.revenue_wmape: 0.20`), decisión de Rigoberto: la verificación real-20261215-1220 (corte 2026-09-15) dio WMAPE revenue 16.7% y ADR 17.9%, con lo que RR/ADR quedaban en `null`. ADR mantiene 25%.
