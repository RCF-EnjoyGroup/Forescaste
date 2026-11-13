# Proposal - long-lead-governance

## Contexto

La pregunta que motivó este trabajo es del negocio: *¿cómo hacemos
confiable el modelo a más de 60 días?* El diagnóstico (corrida
`real-20261111-0842`) mostró dos cosas separadas que conviven bajo una
misma etiqueta:

1. **La precisión del rabillo no era visible**. El panel de veredictos
   juzgaba la precisión por horizonte en tres grupos —corto (≤6d), medio
   (7-29d) y **largo (30d+)**— y el grupo largo promediaba 30-59, 60-89 y
   90+ ponderado por volumen. Con 60-89 en 12.4% y 30-59 en 11.1%, el
   grupo salía "En banda" (< 25%) aunque el 90+ estuviera en 20.3%: el
   horizonte que el negocio pregunta ("más de 60 días") quedaba diluido
   dentro de un grupo que sí cumplía.
2. **No había criterio de consumo publicado**. La documentación técnica
   describía la metodología, pero no declaraba qué se puede hacer con el
   forecast en cada horizonte — de modo que "¿está bueno?" se negocia
   corrida por corrida, y el número puntual a 90 días se consume como si
   fuera un compromiso diario cuando es dirección.

## Propuesta

Dos cambios de REPORTE, sin tocar el modelo ni la calibración:

- **Desglose del rabillo en el panel**: el grupo `largo (30d+)` se parte
  en `medio-largo (30-59d)` y `rabillo (60d+)`, cada uno con su propio
  WMAPE ponderado por volumen y su veredicto contra la misma banda de
  industria (`long`). La fila de convergencia declara además que mide el
  backtest as-of (T-90..T-1), no la ventana de verificación que usan las
  filas de banda industria: las dos cifras del mismo 60-89 no se
  contradicen, miden cosas distintas.
- **Sección de gobernanza en la documentación técnica**: tabla de banda de
  exactitud por horizonte (los umbrales configurables de
  `monitoring.benchmark_bands`, con su fuente) y la regla de consumo — a
  ≤ 30d el punto es comprometible a nivel diario; a > 60d el punto es
  dirección y se consume la banda P10-P90 con granularidad semanal.

**Non-goals**: no se cambian umbrales, no se recalibra la banda, no se
toca el modelo. La palanca 1 (celda de bias del rabillo) y la palanca 2
(calibración de banda por propiedad) van en sus propios cambios.

## Impact

- **Código**: `src/reporting/visual_report.py` (grupos del panel + lente
  declarada en la fila de convergencia), `src/forecasting/runner.py`
  (`_accuracy_band_md` + paso de `benchmark_bands` a `_technical_doc`).
- **Tests**: `tests/test_reporting.py` (cuatro grupos con su pooled exacto
  + el rabillo ya no escondido) y `tests/test_long_lead_governance.py`
  (bandas publicadas y regla de consumo).
- **Comportamiento observable**: el reporte publica la fila
  `WMAPE rabillo (60d+) vs banda industria` y la documentación técnica
  publica la regla de consumo por horizonte.
