## Why

Room Revenue quedó implementado como segundo target pero no publicado: en la corrida en sombra el WMAPE de revenue fue 22.7% y el de ADR 58.0% con sesgo +39.9%, frente a 10.1% de Room Nights. El problema no es el ingreso agregado sino el ADR: hoy se deriva como `revenue / RN` y hereda el error y la mezcla tarifaria del forecast de RN, sin modelo propio.

## What Changes

- Se crea una capacidad de modelado de ADR con target propio, candidatos propios y banda P10/P50/P90, separada del forecast de Room Nights; Room Revenue se publica como `RN publicado × ADR modelado`, conservando la reconciliación de la jerarquía.
- El ADR incorpora variables de mix (segmento ya disponible) y una exportación opcional de mezcla tarifaria (`ratecode` / tipo de habitación) que Sistemas puede agregar; sin esa fuente el motor funciona con las variables actuales y lo declara.
- Se define una **puerta de publicación** medible en ventana de verificación (WMAPE de ADR y de revenue) y un modo sombra para acumular evidencia antes de encender el target.
- Se extienden backtest, evaluación, reporting y monitoreo con métricas, banda, consistencia y drift de ADR.
- **BREAKING**: cuando la puerta se supera y el target se enciende, `final_forecast_revenue` deja de ser `null` en los entregables; los consumidores que hoy asumen nulos deben manejar el campo poblado.

## Capabilities

### New Capabilities
- `adr-modeling`: modelado del ADR como target propio, con mix tarifario, banda de incertidumbre y puerta de publicación.

### Modified Capabilities
- `data-ingestion`: fuente opcional de mezcla tarifaria (ratecode/tipo de habitación) y su detección por rol.
- `feature-engineering`: features de ADR y mix tarifario as-of, con fallback declarado cuando no hay export de tarifa.
- `forecasting`: Room Revenue pasa de target directo/ADR derivado a `RN publicado × ADR modelado`, con banda compuesta.
- `evaluation`: métricas de ADR y puerta de publicación con guardas de denominador y volumen.
- `backtesting`: revisiones y métricas del backtest de ADR.
- `reporting`: KPIs de ADR/RevPAR y columnas de revenue pobladas solo tras la puerta.
- `monitoring`: manifiesto, registro y drift de ADR y de su mix.

## Impact

- Código: `src/data/`, `src/features/`, `src/forecasting/`, `src/models/`, `src/evaluation/`, `src/backtesting/`, `src/reporting/`, `src/monitoring/`.
- Contrato de datos: `README_SISTEMAS.md` y `config.yaml` (nueva fuente opcional de tarifa, knobs de ADR y puerta de publicación).
- Consumidores: dataset Power BI, tabla de forecast y manifiesto; el modo sombra (`--revenue`) queda disponible sin publicar.
- Riesgo: el ADR tiene menos observaciones independientes que las RN y es sensible a mezcla y promociones; la puerta de publicación y el fallback por volumen acotan el riesgo.