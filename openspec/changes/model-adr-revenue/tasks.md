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

## 7. ADR con calendario (conformidad con el spec, 2026-12-15)

Motivo: `adr-modeling` exige candidatos de ADR con features de calendario y
pickup, pero `adr.candidates` quedó en `[seasonal_naive, ets, sarimax]`, que
no usan el calendario de feriados. En futuro-20261215-1438 el ADR de LIREL
salió plano (388) contra 630–810 el año previo en las mismas fechas de fin de
año (RR ~2.9 M vs ~3.7 M con ADR del año previo).

- [x] 7.1 Candidato `adr_ly_trend`: ADR del año previo alineado por calendario (mismo día de semana, −364 d; dentro de una ventana de feriado, misma posición en la ventana del mismo feriado del año previo, cubre feriados movibles) × tendencia reciente as-of (ADR últimos 56 d / mismo tramo alineado del año previo, acotada). Sin pickup. Sin año previo: nivel reciente con perfil de día de semana.
- [x] 7.2 Candidato `adr_gbm`: GBM directo (no recursivo) sobre ADR relativo al nivel as-of, con calendario (día de semana, mes, día del año, distancia a feriado, ventana de feriado), ADR del año previo alineado y señal de pickup (RN en libros y lead). Ablación sin pickup en el A/B.
- [x] 7.3 Los candidatos nuevos solo entran al benchmark de ADR (`real_fold_metrics(models=...)`); el benchmark de RN no cambia.
- [x] 7.4 Tests: alineación de feriado movible, sin lookahead, fallback sin año previo, RN intacto.
- [x] 7.5 A/B pre-registrado (`scripts/ab_adr_calendar.py`), ver criterios abajo.
- [x] 7.6 Veredicto, `adr.candidates` y spec (si el GBM con pickup nunca gana a su ablación sin pickup, el spec deja de exigir pickup para ADR).

### Pre-registro del A/B (escrito antes de correrlo)

Pipeline evaluado: el de producción de ADR (folds de ADR 4 × 90 d as-of el
corte → selección por propiedad con margen e histéresis apagada →
`build_adr_forecast` con `rate_mix.csv`), sin corrección de nivel.
Métrica: WMAPE de ADR en fechas con RN real > 0 (definición de la puerta),
y sesgo.

Brazos: A = `[seasonal_naive, ets, sarimax]` (actual); B = A + `adr_ly_trend`;
C = A + `adr_gbm`; D = A + ambos. Ablación: `adr_gbm` sin pickup.

Ventanas:
- Fin de año 2025: estancias 2025-12-15 .. 2026-01-05, cortes 2025-09-16, 2025-10-16, 2025-11-15, 2025-12-01 y 2025-12-14.
- Semana Santa 2026: estancias 2026-03-28 .. 2026-04-06, cortes 2026-01-05, 2026-02-01, 2026-03-01 y 2026-03-20.
- Control (ventana de la puerta): estancias 2026-09-16 .. 2026-12-14, corte 2026-09-15.

Criterios (un brazo se adopta solo si cumple todos):
- C1: WMAPE de ADR agregado en las ventanas de feriado mejora ≥ 15% relativo vs A.
- C2: |sesgo| de ADR en las ventanas de feriado baja vs A.
- C3: en la ventana de control el WMAPE de ADR no empeora más de 1.0 pp vs A y queda < 25%.
- C4: ninguna propiedad empeora más de 5 pp de WMAPE de ADR en las ventanas de feriado.
Entre brazos que cumplen, gana el de menor WMAPE en feriados; empate (< 0.5 pp) → el más simple (B).

### Veredicto del A/B (2026-12-15)

`scripts/ab_adr_calendar.py`, 10 cortes, salida en `outputs/ab_adr_calendar/`
(`resumen.json`, `selecciones.json`, `detalle.csv`). WMAPE / sesgo de ADR:

| Brazo | Feriados | Fin de año 2025 | Semana Santa 2026 | Control | C1–C4 |
|---|---|---|---|---|---|
| A actual | 31.8% / −31.0% | 37.4% | 18.5% | 17.9% | — |
| B + adr_ly_trend | 24.3% / −22.2% | 26.6% | 19.0% | 13.9% | ✓ |
| C + adr_gbm | 23.8% / −22.0% | 26.4% | 17.7% | 14.7% | ✓ |
| **D + ambos** | **23.3% / −21.3%** | **25.6%** | **17.8%** | **14.4%** | ✓ |
| C sin pickup | 23.8% / −21.9% | 26.2% | 18.3% | 13.4% | ✓ |

- Gana D (menor WMAPE en feriados; ventaja sobre C de 0.52 pp, fuera del empate de 0.5 pp). `adr.candidates: [seasonal_naive, ets, sarimax, adr_ly_trend, adr_gbm]`.
- Por propiedad en feriados (A → D): CORIN 38.1% → 14.4%, FIESTA 16.0% → 10.5%, LIREL 37.6% → 34.5%, MARINA 19.8% → 20.1%, SJOSL y VILLAS sin cambio (36.1%, 27.0%). Peor propiedad: +0.28 pp (C4).
- Pickup (ablación C vs C sin pickup): en feriados 23.79% vs 23.84% (empate), en control 14.7% vs 13.4% (sin pickup mejor). La señal de libros en RN no aporta ganancia medible al ADR; el spec la sigue permitiendo y `adr_gbm` la usa como feature, pero queda documentado que no es la fuente de la mejora.
- Pendiente: el sesgo de fin de año sigue en −23% (antes −37%): el ADR del pico se subestima menos, pero aún se subestima. LIREL (252 tarifas) es la propiedad con más brecha.

