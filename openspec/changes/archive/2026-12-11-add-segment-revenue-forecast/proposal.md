## Why

Revenue Management hoy solo consume el forecast total de Room Nights por propiedad: no ve la mezcla por segmento de mercado ni el Room Revenue proyectado, que son las dos variables con las que se decide tarifa, mix y aceptación de grupos. Además `demand_daily.csv` ya exporta `room_revenue` y el motor lo ignora, y los segmentos existen en la base (`enjoy_fac_hotel.eh_segment` → `enjoy_segment.market_segment_description`) pero no viajan en las fuentes.

## What Changes

- Las fuentes de demanda y pickup incorporan `market_segment` (mapeado desde `enjoy_segment`) y el motor consume `room_revenue` como segundo target; el agregado base Property × Stay Date se conserva como total reconciliado.
- El forecast pasa a la jerarquía Property × Segment × Stay Date con reconciliación bottom-up al total de la propiedad: la suma de segmentos ES el total publicado y la brecha se reporta.
- Room Revenue se pronostica como target propio (champion/challenger por target, banda P10/P50/P90 e intervalos), con ADR implícito `revenue / RN` publicado y consistencia cruzada entre ambos forecasts.
- La capacidad física sigue siendo un techo a nivel PROPIEDAD: los segmentos comparten la misma capacidad, nunca la multiplican; el piso de reservas y el techo se aplican al total y se distribuyen a segmentos.
- Evaluación: WMAPE/bias/MAE de revenue y ADR además de RN, desglose por segmento con guardas de volumen mínimo (un segmento pequeño no contamina la lectura).
- Reporting: tabla de forecast y dataset Power BI con dimensión segmento y área de revenue; KPIs nuevos (Forecast Room Revenue, ADR, RevPAR, mix por segmento); secciones por segmento en el reporte HTML.
- Monitoreo: manifiesto y registro entre corridas declaran catálogo de segmentos, campeones por target, brecha de reconciliación y drift por segmento.
- Backtesting: revisiones y métricas de revenue/segmento junto a las de RN.
- **BREAKING**: el grano de la tabla de forecast deja de ser una fila por propiedad × fecha; los consumidores que asumen unicidad en ese grano deben usar la fila de total (o agregar por propiedad × fecha).

## Capabilities

### New Capabilities
<!-- Ninguna: el cambio se organiza dentro de las capacidades existentes del proyecto. -->

### Modified Capabilities
- `data-ingestion`: detección de los roles segmento y revenue, validación del catálogo de segmentos y conservación del agregado base.
- `feature-engineering`: features de mix de segmento, pickup por segmento, ADR y estacionalidad por segmento, siempre as-of.
- `forecasting`: granularidad por segmento con reconciliación y Room Revenue como segundo target con su banda.
- `evaluation`: métricas de revenue y ADR, desglose por segmento y consistencia RN ↔ revenue.
- `backtesting`: métricas y revisiones del backtest para revenue y segmento.
- `reporting`: columnas de la tabla final, dataset Power BI, KPIs ejecutivos y vista HTML.
- `monitoring`: manifiesto, registro entre corridas y drift con segmento y revenue.

## Impact

- Código: `src/data/schema.py` (roles de columna), `src/features/` (segmento, ADR), `src/forecasting/` (`core.py`, `runner.py`, `constraints.py`), `src/models/` (candidatos por target), `src/evaluation/`, `src/reporting/forecast_table.py` y `visual_report.py`, `src/monitoring/`, `src/backtesting/`.
- Contrato de datos: `README_SISTEMAS.md` (queries de exportación con `market_segment` y `room_revenue`) y `config.yaml` (knobs de segmentos, revenue y guardas de volumen).
- Consumidores: dataset Power BI, Excel de vintages, manifiesto y registro entre corridas.
- Riesgo operativo: el número de series crece (propiedad × segmento × target) y con él el costo de cómputo; las guardas de volumen mínimo y el agrupamiento configurable de segmentos lo acotan.
