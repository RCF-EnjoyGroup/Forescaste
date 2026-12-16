# Enterprise Room Nights Forecasting Engine — Enjoy Costa Rica

Motor de pronóstico de **room nights** (RN) para el portafolio hotelero de Enjoy
Costa Rica. Toma las tres fuentes reales (demanda realizada, reservas en libros
por anticipación y capacidad oficial), valida sin fugas, entrena/cronometra
candidatos, pronostica el horizonte configurado y publica **10 entregables**
listos para Power BI, todo reproducible desde una semilla.

---

## Requisitos

- Python **≥ 3.11** (verificado con 3.11)
- Instalación de dependencias:

```bash
pip install -r requirements.txt
```

---

## Datos

Las tres fuentes reales viven en `data/` (rutas configurables en
`config.yaml → data.sources`):

```
data/
├── demand_daily.csv     # demanda realizada  → property, stay_date, market_segment, rooms_sold, room_revenue
├── pickup_by_lead.csv   # reservas en libros → property, stay_date, market_segment, lead_days, rooms_booked
├── capacity_daily.csv   # capacidad oficial   → property, business_date, available_rooms
├── events.csv           # OPCIONAL: eventos privados → event_name, event_date, property
└── rate_mix.csv         # OPCIONAL: mezcla tarifaria → solo ADR/Revenue (adr.rate_mix_path)
```

`rate_mix.csv` lo lee el modelo de ADR/Revenue (`revenue.enabled` /
`adr.enabled` en `config.yaml`, encendidos por defecto desde 2026-12-15: cada
corrida calcula RN, RR y ADR); no interviene en el forecast de Room Nights.

El contrato exacto de exportación (queries SQL para Sistemas, formato,
cadencia y checklist de verificación) está en
[README_SISTEMAS.md](README_SISTEMAS.md). `data/` nunca se commitea
(.gitignore).

---

## Uso

### 1. Corrida de verificación (default)

```bash
python -m src.forecasting.run_real
```

Fija el corte en `último real − horizonte` (90d) y pronostica **esa ventana
que ya tiene reales observados**: así MAPE/WMAPE se miden de verdad contra lo
que ocurrió. Es control de calidad del motor, **no** un pronóstico operativo —
su ventana termina en el último real. El campeón del benchmark (elegido con
folds trimestrales por propiedad, sin solape con la ventana de reporte)
**opera el forecast** — global y por propiedad cuando la evidencia lo
justifica — y el backtest T-90…T-1 muestreado alimenta los residuos por
banda de lead de P10/P50/P90 y el entregable `backtesting_report.json`.
Salida con código `0` solo si los 5 criterios de aceptación pasan. Cada corrida
deja además un registro en `outputs/monitoring/run_registry.json` (estado
entre corridas: la siguiente compara sus métricas contra estas, retiene o
reemplaza al campeón por propiedad con histéresis y puntúa el forecast
publicado contra los reales que se materialicen).

### 2. Corrida futura (pronóstico operativo)

```bash
python -m src.forecasting.run_real --futuro                  # hasta 31-dic del último año con reales
python -m src.forecasting.run_real --futuro --hasta 2027-03-31
```

**Este es el modo que usa el negocio**: corte = **último real** y horizonte
hasta `--hasta`. Entrena con todo el histórico disponible. La ventana futura
todavía no tiene reales, así que métricas, desgloses y banda provienen de un
**backtest real sobre la ventana anterior** al corte — y ese backtest es el
pipeline completo corrido *as-of*: la selección del campeón se repite con
corte al **inicio** de la ventana de backtest (sin ventaja retrospectiva) y
el campeón resultante la opera con el mismo fit/predict/blend y las mismas
restricciones de piso/techo del forecast publicado. Las métricas describen
exactamente lo que operó (`eval_model_by_property` en el manifiesto) y el
manifiesto lo etiqueta `metrics_source: injected_backtest`. Jamás se
inventan reales futuros.

### Parámetros por entorno (sin tocar código)

| Variable | Efecto |
|---|---|
| `FORECAST_HORIZON` | horizonte en días (default 90) |
| `RETRAIN_FREQUENCY` | política de re-entrenamiento (default monthly) |
| `MIN_HISTORY` | histórico mínimo para re-entrenar (default 365) |
| `RANDOM_SEED` | semilla (default 42) |

---

## Salida

Cada corrida esquiva `outputs/runs/<real|futuro>-<YYYYMMDD-HHMM>/` con los
**10 entregables** + manifiesto:

```
outputs/runs/futuro-20261009-2027/
├── data_quality_report.json
├── eda_report.json
├── feature_engineering_report.json
├── model_benchmark.md
├── backtesting_report.json
├── forecast_accuracy_report.json
├── future_forecast_dataset.csv      # ← el pronóstico (P10/P50/P90, ≤ capacidad)
├── model_explainability_report.csv
├── powerbi/                         # ← datasets por área para Power BI
│   ├── forecast.csv · accuracy.csv · pickup.csv · model.csv
├── technical_documentation.md
├── run_manifest.json                # ← semilla, períodos, fingerprint (reproducible)
├── vintage_tracking_detail.csv      # ← forecast publicado vs real, estancia por estancia
│                                      (aparece cuando hay reales materializados del
│                                       pronóstico de la corrida anterior)
└── report.html                      # ← vista de revisión auto-explicada con gráficos
```

### `outputs/powerbi/` — almacén consolidado para Power BI

Carpeta fija que **cada corrida actualiza** (no cambia de ruta): conecta
Power BI una sola vez a esta carpeta. Modelo estrella en CSV
(`monitoring.powerbi_store_path`; vacío = apagado):

| Archivo | Grano | Contenido |
|---|---|---|
| `fact_forecast.csv` | corrida × propiedad × fecha × segmento | `otb_rn`, `fc_rn`, `p10_rn`, `p90_rn`, `pickup_esperado_rn`, `fc_revenue`, `fc_adr`, `lead_days`, modelos, `revenue_publicado`, `run_id`, `modo`, `cutoff`, `ultima_corrida` |
| `fact_real.csv` | propiedad × fecha × segmento | `real_rn`, `real_revenue`, `segmento_modelado` |
| `fact_capacidad.csv` | propiedad × fecha | `capacidad` |
| `fact_precision.csv` | corrida × nivel | WMAPE, MAPE, sesgo, MAE y n_obs de RN (global, propiedad, banda de lead), ADR, revenue y ADR de temporada alta |
| `dim_fecha.csv` | fecha | año, mes, semana, día de semana, fin de semana, feriado, ventana de feriado |
| `dim_propiedad.csv` | propiedad | modelo de RN y de ADR de la última corrida, capacidad actual |
| `dim_segmento.csv` | segmento | catálogo |

Relaciones: `fact_*[property]` → `dim_propiedad`, `fact_*[stay_date]` →
`dim_fecha[fecha]`, `fact_forecast/fact_real[market_segment]` → `dim_segmento`.

- El forecast **acumula** corridas: filtra `ultima_corrida = TRUE` (y `modo`)
  para la vista del día, o compara cortes entre sí y contra el real.
- No hay fila ALL: el total por propiedad lo suma Power BI, sin doble conteo.
  La capacidad vive en `fact_capacidad` porque no es sumable por segmento.
- El real se reescribe en cada corrida (2 años antes del primer corte en
  adelante), así que se completa solo a medida que pasan las fechas.
- `segmento_modelado = FALSE`: segmentos chicos sin pronóstico propio; su
  volumen lo absorben los segmentos modelados de la propiedad. El total por
  propiedad es exacto.
- On the books existe solo en RN (las fuentes no traen revenue en libros).
  Revenue y ADR quedan vacíos cuando la puerta de publicación no pasó.

### `report.html` — vista de revisión auto-explicada

Además de los 10 entregables, cada corrida genera un **reporte HTML
autocontenido** (`report.html`, se abre en el navegador sin instalar nada ni
conexión) con las gráficas de revisión embebidas en base64. Es
**auto-explicado**: cualquier lector —técnico o de negocio— entiende qué
significa cada sección y si las métricas están bien.

**Identidad visual (nivel producción):** membrete de corrida con monograma y
banda de metadatos (corrida, modo, ventana, campeón, generado), KPIs con
números serif editoriales y dígitos tabulares, secciones agrupadas por orden
de lectura (Resumen ejecutivo → Precisión → Pronóstico → Contexto), gráficos
con estilo unificado de la casa (paleta petróleo/terracota, sin adorno) y
lámparas de veredicto — imprimible y presentable.

**Guía de lectura embebida:**
- **Interpretación y validación** (primera tarjeta): tabla de veredictos por
  métrica — WMAPE, bias, **precisión por horizonte contra bandas de la
  industria** (corto ≤6d <7% · medio 7-29d <18% · largo 30d+ <25%, perfil
  resort/estacional configurable en `monitoring.benchmark_bands`; estándar
  operativo HospitalityOS 2026), cobertura de banda (vs 80% nominal),
  convergencia del error, significancia del campeón (DM), cold start, drift
  YoY, estado del registro, **forecast publicado vs reales (vintage)** con
  la **señal de rastreo por propiedad** (|TS| ≤ 4 en control) y
  **revisión entre corridas** (delta del forecast sobre estancias comunes
  aún futuras)
- **Glosario rápido** (última tarjeta): WMAPE, MAPE, bias, lead days, P10/P50/P90, fold
- Cada sección lleva su **guía plegable** «¿Cómo leer esta sección?» — qué
  muestra, cómo interpretarla y qué decisión alimenta

**Secciones (todas defensivas ante datos ausentes):**

- **Forecast** · serie diaria del portafolio con banda P10/P50/P90
- **Forecast vs Real** · superposición y dispersión (solo en corridas de
  verificación, donde hay reales)
- **Forecast por propiedad** · small multiples por hotel: P50, banda P10/P90,
  techo de capacidad, reales y el modelo que opera cada propiedad
- **Benchmark** · WMAPE por modelo, campeón destacado
- **Pickup** · RN ya reservados por banda de anticipación
- **Ocupación** · forecast contra el techo de capacidad
- **Accuracy por propiedad** · barras de WMAPE + tabla con modelo, MAPE, bias,
  **cobertura de banda por propiedad** (verde/ámbar/rojo vs 80% nominal) y
  bandera ⚠ provisional para propiedades cold start
- **Revisiones T-90..T-1** · WMAPE del backtest por propiedad y convergencia del
  error por banda de lead (una línea por hotel)
- **EDA** · volumen diario de room nights

Es una **vista**: la lógica vive en `src/` (`reporting/visual_report.py`) y el
reporte solo importa y presenta (spec reporting: los notebooks/reportes no
llevan lógica). Los veredictos son ayuda de lectura — los gates duros viven
en los criterios de aceptación del runner y el gate de calidad de datos. No
cuenta entre los 10 entregables y nunca rompe la corrida si faltan datos —
las secciones ausentes se omiten con un mensaje. Los KPIs ejecutivos
aparecen como tarjetas arriba.

```bash
# abrir el último reporte (Windows)
start outputs/runs/futuro-20261010-0754/report.html

# regenerar el reporte de una corrida SIN re-correr el pipeline (p. ej.
# tras mejorar la presentación): reconstruye la vista desde los entregables
python scripts/regen_report.py outputs/runs/real-20261020-0746
```

---

## Estructura

```
src/
├── config.py            # config.yaml + overrides de entorno
├── data/                # ingesta, detección de esquema, pipeline
├── validation/          # calidad de datos, gate, suite de leakage (as-of)
├── features/            # calendario, demanda, pickup, capacidad, as-of
├── models/              # baselines + 7 candidatos (SARIMAX, LightGBM, XGBoost, CatBoost, ETS…)
├── backtesting/         # snapshots y backtest expanding window
├── evaluation/          # métricas, ventanas, desgloses, selección de campeón, multi-paso
├── forecasting/         # runner end-to-end, restricciones, CLI run_real.py
├── explainability/      # importancia de features + SHAP
├── monitoring/          # drift YoY, outliers, re-entrenamiento, registro entre corridas, tracking vintage, manifiesto
└── reporting/           # benchmark, tabla de forecast, KPIs, dataset Power BI, entregables
tests/                   # 510 tests
openspec/                # specs, propuestas y changelog del proyecto
```

---

## Garantías del pipeline

- **Sin fugas (leakage)**: todo se calcula as-of; la suite `validation/leakage`
  corre COMPLETA en la corrida productiva (capacidad incluida en el perímetro)
  y falla la corrida si algún feature lee el futuro o incluye el target de la
  propia fila en su ventana.
- **El campeón opera**: el forecast lo genera el modelo ganador del bake-off
  (global y por propiedad); benchmark, manifiesto, tabla de salida y Power BI
  declaran el mismo campeón. En modo `--futuro` también opera la **evaluación**:
  las métricas inyectadas miden el campeón seleccionado as-of al inicio de la
  ventana de backtest (`eval_model_by_property`), nunca un modelo sustituto.
- **Gate de calidad con dientes**: un status `fail` del Data Quality Report
  detiene la corrida antes de entrenar y no publica forecast.
- **Sin doble conteo**: la demanda pasa por filtros (`snap_flag`, ratecodes de
  ajuste) definidos en el contrato de datos.
- **Propiedades cerradas excluidas**: `data.excluded_properties` en
  `config.yaml` (hoy LIRAK y LAPAS) las saca de toda la corrida; el manifiesto
  y el accuracy report declaran la exclusión.
- **Curva de pickup estacional**: a leads ≥ `pickup_curve.season_min_lead`
  (30) la curva se condiciona por la temporada de la fecha de estancia — el
  forecast a largo plazo converge al nivel estacional del stay; a leads
  cortos se preserva el pooling por propiedad. Los bins de lead son
  **bordes explícitos densos a leads cortos** (`pickup_curve.bin_edges`):
  la curva de reservas es cóncava y con bins uniformes de ~9 días el lead 1
  y el lead 9 compartían pickup esperado — sobre-pronóstico al cierre de la
  reserva, exactamente donde el negocio decide.
- **Feriados CR + US como señal de largo plazo**: calendario confiable
  (librería `holidays`: Semana Santa movible, Thanksgiving, Memorial, Día de
  la Madre…) con ventanas de viaje ±`window_days`; la curva de pickup gana un
  nivel de condicionamiento por ventana de feriado (con umbral propio y
  fallback) y los candidatos ML reciben `days_to_nearest_holiday` y
  `lead_days` (anticipación de la estancia — exógena, sin fuga).
- **Eventos privados opcionales** (`data.events.csv`, contrato en
  README_SISTEMAS.md): conciertos/congresos/torneos con scoping por propiedad;
  sin archivo el motor queda idéntico y el manifiesto declara la fuente
  ausente.
- **`final_forecast ≤ capacity`** en el 100% de los registros, **y también
  `p90 ≤ capacity`**: la banda de incertidumbre jamás publica valores
  físicamente imposibles.
- **Evaluación honesta**: folds de selección trimestrales con ventana del
  horizonte operativo completo (`benchmark.fold_horizon_days`, default 90 —
  la selección es sensible al régimen largo leads 30–90, no solo a leads
  cortos), sin solape con la ventana de reporte, prueba Diebold-Mariano
  del campeón contra el subcampeón con corrección HAC al largo real de la
  ventana de fold (empate → parsimonia), cobertura de
  evaluación reportada (propiedades dentro/fuera de la ventana) y desglose
  por propiedad persistido en el accuracy report y Power BI. El override
  por propiedad exige un **margen de materialidad del 5%** sobre el campeón
  global: con 4 folds las diferencias pequeñas son ruido y sin margen el
  modelo por propiedad oscilaba entre corridas.
- **Cobertura empírica de la banda**: el accuracy report publica la
  cobertura de P10–P90 contra reales (global, por propiedad, por banda de
  lead y la matriz propiedad × banda) cuando la ventana evaluada tiene
  reales — una banda honesta contiene el 80% nominal; el desglose expone
  las celdas mal calibradas y el monitoreo alerta desviaciones > 7.5pp.
- **Banda conformal + corrección de bias**: la banda usa los cuantiles
  COMPLETOS del residuo del forecast operativo (−q90, −q10): contiene el
  80% nominal de la muestra de calibración por construcción, sesgo
  incluido (la banda de-mediaada perdía la masa del sesgo: CORIN 67%,
  FIESTA 68% vs 80% nominal). El sesgo sistemático se corrige en el
  PUNTO por (propiedad × banda) con evidencia de folds, shrinkage por
  tamaño de muestra y clip ±30% — el backtest documentaba
  sobre-pronóstico de +23%/+30% a leads 60–90+. El factor viaja en el
  dataset publicado (`bias_correction_factor`).
- **Monitoreo con estado (registro entre corridas)**: `outputs/monitoring/
  run_registry.json` persiste métricas, campeón y cobertura de cada
  corrida (append-only, atómico, jamás rompe) y habilita: drift de
  métricas contra la corrida anterior (10.1 real), re-entrenamiento con
  días/registros-nuevos reales (10.4), histéresis del campeón por
  propiedad (el incumbente se retiene salvo ventaja material — los
  empates DM son ruido, no evidencia) y tracking vintage.
- **Drift de demanda accionable**: por propiedad contra la misma ventana
  calendario un año atrás (YoY, PSI con 5 bins y suavizado de conteos,
  umbrales calibrados para n=90) — la referencia "primera mitad del
  histórico" disparaba 22σ en cada corrida por el crecimiento del
  portafolio. Propiedades con < 365d quedan documentadas como no
  evaluables. Outliers con baseline rodante local (el arranque de una
  propiedad nueva no es "evento").
- **Tracking vintage + revisión entre corridas**: el forecast publicado
  por la corrida anterior se puntúa contra los reales materializados
  (por vintage y banda de lead, con su cobertura de banda) y la revisión
  entre corridas (delta sobre estancias comunes) se publica en los KPIs
  (`forecast_vs_previous`). La **señal de rastreo por propiedad**
  (Σ error con signo ÷ desviación media, umbral clásico |TS| ≤ 4)
  controla el sesgo sistemático acumulado que el MAPE esconde.
- **Cold start declarado**: propiedades con < 365d de histórico se
  publican como **provisionales** (manifiesto `cold_start_properties` y
  documentación técnica); el forecast no las oculta, las etiqueta.
- **Baseline exigente**: `seasonal_naive` usa la media de las últimas 4
  ocurrencias del mismo día de semana (no una sola observación) — el
  benchmark solo es creíble si ganarle al baseline cuesta algo.
- **Reproducible**: misma seed → mismas predicciones, verificado por test.

---

## Tests

```bash
python -m pytest -q          # 510 tests
```

Cobren la cadena completa (e2e), esquema alternativo, as-of/leakage,
restricción de capacidad, calidad de datos, manifiesto reproducible y el modo
`--futuro`. La suite de remediación (`tests/test_remediation.py`) blinda los
hallazgos del diagnóstico: campeón operativo, coherencia entre entregables,
gate de calidad con dientes, lags calendario, rollout ML sin off-by-one,
significancia Diebold-Mariano, bandas ancladas/capadas y cobertura de
evaluación. La revisión externa de data science (2026-10-15) sumó blindajes:
el backtest del modo futuro opera el campeón seleccionado as-of (no un modelo
sustituto), el margen de materialidad del override por propiedad, los bordes
de bins densos a leads cortos, la media de K ocurrencias en el baseline y la
cobertura empírica de la banda. La revisión de producción (2026-10-19) sumó:
banda conformal (cuantiles completos del residuo — cobertura nominal por
construcción), corrección de bias del punto por (propiedad × banda) con
shrinkage, registro de estado entre corridas (drift de métricas y
re-entrenamiento con memoria, histéresis del campeón), drift YoY por
propiedad con PSI calibrado, outliers con baseline local, tracking vintage
del forecast publicado y cold start provisional declarado
(`tests/test_bias_correction.py`, `tests/test_run_registry.py`,
`tests/test_accuracy_tracking.py`).

---

## Documentación

- [README_SISTEMAS.md](README_SISTEMAS.md) — contrato SQL de exportación para
  el equipo de Sistemas (3 queries obligatorias: demanda, pickup y capacidad;
  más las fuentes opcionales de eventos y `rate_mix.csv`, Query 5).
- `openspec/` — specs por capacidad, propuestas y changelog.
- `outputs/runs/<corrida>/technical_documentation.md` — documentación técnica
  de cada corrida (incluye limitaciones y origen de las métricas).
