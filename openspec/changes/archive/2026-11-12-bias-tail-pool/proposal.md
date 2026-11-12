# Proposal - bias-tail-pool

## Contexto

La corrida de verificación `real-20261111-0842` deja el rabillo largo del
horizonte (leads ≥ 60) como la zona de mayor sesgo del portafolio, y la
causa no es el modelo sino la MUESTRA de calibración:

| banda | backtest T-90..T-1 | obs por propiedad | celdas de bias corregidas |
|---|---|---|---|
| 60-89 | WMAPE 19.7%, bias +3.5% | 120 (30d × 4 folds) | 3 de 6 propiedades |
| 90+ | WMAPE 31.9%, **bias +16.9%** | **4** (1d × 4 folds) | **0 de 6** |

Con 4 folds × 90d de horizonte, el lead 90 es UN día del horizonte: 4
observaciones por propiedad, siempre por debajo de `min_obs: 20`. Las 6
celdas `90+` del manifiesto quedan bloqueadas con
`reason: "n<20 o sin reales"`, y el sesgo documentado a ese lead (+16.9%,
FIESTA +26.4% en el backtest) **nunca se corrige por construcción**,
mientras la banda hermana `60-89` —misma física de reserva, on-the-books
cubre poco y el pickup esperado domina el punto— tiene ~120 observaciones
y sí corrige (FIESTA ×1.045, LIREL ×1.075, SJOSL ×0.926).

El sesgo a 90+ no es un artefacto de muestra chica: replicación
out-of-sample independiente (n≈600 por propiedad, mismos datos) encuentra
SJOSL +17.2%, VILLAS +5.6%, CORIN −5.0%, FIESTA −6.0% a 60-90.

## Propuesta

Un knob `monitoring.bias_correction.pool_long_tail` (default **ON**, a
diferencia de los knobs previos de calibración, porque aquí NO se calibra
contra una muestra distinta: se AGREGA la muestra del mismo rabillo) que
une `60-89` y `90+` en UNA celda de estimación `(propiedad, "60+")`:

- el estimador existente (todos sus gates: consistencia de signo entre
  folds, `min_obs`, shrinkage por muestra, clip `max_rel`) opera sobre la
  celda agrupada (n≈124);
- el factor se publica **expandido** a las bandas canónicas, de modo que
  `apply_bias_factors`, los residuos de banda, el dataset Power BI y la
  cuadrícula del manifiesto no cambian de forma;
- cada celda del rabillo declara `cal_band`, `cal_n_obs` y
  `rel_bias_banda` además de sus campos de siempre, para que la
  agregación sea auditable;
- con `seasonal_cells` activo, las celdas estacionales del rabillo se
  estiman agrupadas `(propiedad, "60+", temporada)` y se expanden igual.

**Non-goals**: no se tocan las bandas canónicas del reporte, la selección
de campeón, los intervalos P10-P90, el piso de reservas ni el techo de
capacidad. No se agrupa el resto del horizonte (leads ≤ 59 mantienen su
celda: su muestra ya es suficiente). No se reabre `seasonal_cells`
(default OFF por A/B negativo del 2026-10-30).

## Impact

- **Código**: `src/evaluation/breakdowns.py` (`calibration_band`),
  `src/forecasting/core.py` (`lead_bias_factors`: parámetro
  `pool_long_tail` + celda de calibración + expansión al publicar),
  `src/forecasting/runner.py` y `src/forecasting/run_real.py` (pasan el
  knob), `config.yaml` (knob documentado), tests
  (`tests/test_bias_tail_pool.py`), script de A/B
  (`scripts/ab_bias_tail_pool.py`).
- **Comportamiento observable**: el punto publicado a lead 90 (y a 60-89
  en propiedades cuya celda agrupada pasa los gates) se corrige con
  ~124 observaciones en lugar de quedar sin corregir.
- **Riesgo**: bajo. El cambio solo afecta la estimación de factores; la
  aplicación, las restricciones y los intervalos son idénticos.
  Reversión = flag en config.
- **Criterio de aceptación** (definidos antes de correr): sesgo a 90+
  < 8pp · WMAPE 60-89 ≤ 25% y sin subir > 1pp · |bias| 60-89 no empeora
  · propiedades fuera de ±7.5pp de cobertura de 4/6 a ≤ 2/6 · WMAPE
  global no empeora > 0.5pp.

## Resultado del A/B (2026-11-12)

Dos corridas de verificación con el mismo corte (2026-08-12) y el mismo
estado de registro: `real-20261112-1028` (OFF) vs `real-20261112-1034`
(ON). Los 5 criterios se cumplen (detalle en `tasks.md`): WMAPE global
11.89% → 11.87%, WMAPE 60-89 12.39% → 12.35%, |bias| 60-89 sin empeorar
en ninguna propiedad, y 2 celdas `90+` corregidas por primera vez (LIREL
×1.0734, SJOSL ×0.915) donde antes ninguna podía estarlo.

La primera pasada del A/B (sin la composición) **falló** tres criterios:
la celda agrupada de FIESTA se bloqueó por consistencia 50% — sus folds
sub-estiman a 60-89 (−5.6%) y sobre-estima a 90+ (+26%), señales
opuestas — y al no haber fallback FIESTA perdió la corrección que ya
tenía (×1.0445 → 1.0), con WMAPE 5.62% → 8.49% a 60-89. Ese hallazgo
quedó incorporado como requisito: **agrupar nunca resta correcciones**
(celda agrupada → celda propia de la banda → 1.0).
