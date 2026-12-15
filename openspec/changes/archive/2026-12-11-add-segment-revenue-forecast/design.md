## Context

Ver `proposal.md` para la motivación. Este diseño parte del estado real del motor:

- Las fuentes se detectan por rol de columna en `src/data/schema.py` (propiedad, fecha, demanda, pickup, capacidad, snapshot, lead) y `demand_daily.csv` ya exporta `room_revenue`, que hoy se ignora.
- El forecast se produce a nivel propiedad en `src/forecasting/runner.py` (`run_end_to_end`) con candidatos champion/challenger en `src/models/`, y la reconciliación jerárquica ya tiene precedente bottom-up en `src/forecasting/constraints.py` (`reconcile_portfolio`).
- La evaluación (`src/evaluation/`) y los entregables (`src/reporting/forecast_table.py`, `visual_report.py`) asumen el grano `Property × Stay Date`.
- El segmento existe aguas arriba (`enjoy_fac_hotel.eh_segment` → `enjoy_segment.market_segment_description`) y se usa hoy solo para excluir `Complimentary` en la extracción (v0.6.0).

## Goals / Non-Goals

**Goals:**
- Incorporar `market_segment` y `room_revenue` sin romper las corridas existentes ni el grano base.
- Pronosticar RN y revenue en la jerarquía `Property × Segment × Stay Date`, reconciliados al total de propiedad.
- Mantener una sola definición de verdad: el total publicado manda; los segmentos se reconcilian a él.
- Que todo sea auditable: catálogo, campeones por target, brecha de reconciliación y fallbacks en el manifiesto.

**Non-Goals:**
- Forecast por canal, tipo de habitación o ratecode (el segmento es la única dimensión nueva).
- Pricing prescriptivo o elasticidad tarifa-demanda: se pronostica revenue, no se recomienda tarifa.
- Cambiar las fuentes del motor: siguen siendo los tres agregados (más eventos opcionales).

## Decisions

### 1. El segmento viaja en la exportación, no se re-deriva en el motor
Sistemas agrega `market_segment` en las queries de demanda y pickup (LEFT JOIN a `enjoy_segment` para conservar filas sin mapeo) y el loader lo detecta por rol. La exclusión de `Complimentary` se mantiene aguas arriba.

- *Por qué*: el motor no accede a tablas crudas; re-derivar el mapeo requeriría una fuente que el pipeline no tiene.
- *Alternativa descartada*: agrupar por `eh_segment` crudo en el motor y mapear con un catálogo local — duplica la tabla de negocio y se desincroniza.

### 2. Compatibilidad total: sin segmento/revenue la corrida es la actual
Si la fuente no trae segmento, el loader crea el segmento implícito `ALL`; si no trae `room_revenue` y el target de revenue está apagado, la corrida solo-RN continúa con advertencia. Con los knobs apagados, la salida debe ser equivalente (mismas filas agregadas) a la corrida previa.

- *Por qué*: los equipos de sistemas y de análisis migran a su ritmo; una fuente vieja no puede inutilizar el motor.

### 3. Total primero, segmentos reconciliados por ajuste multiplicativo acotado
El total de propiedad se sigue pronosticando con el pipeline actual (champion/challenger, piso de reservas, techo de capacidad). En paralelo se pronostica cada segmento con su modelo o fallback de mix; luego se escala el vector de segmentos para que sume exactamente al total publicado, y se reporta la brecha pre-ajuste y el factor aplicado.

- *Por qué*: el total es el número que el negocio ya consume y el que respeta la capacidad física compartida; escalar segmentos conserva su dinámica relativa y garantiza la suma.
- *Alternativa descartada*: sumar segmentos como total (bottom-up puro) — el total heredaría el ruido de los segmentos chicos y podría violar capacidad/piso.
- *Guardas*: el ajuste se acota con un clip configurable; un segmento nunca baja de su on-the-books cuando el total lo permite; el orden por demanda se preserva. Si el clip no permite cuadrar, el total manda y el faltante se declara (nunca se viola la capacidad).

### 4. Selección por segmento solo con evidencia suficiente
Cada segmento compite en el benchmark con folds propios si supera el mínimo de observaciones; si no, opera el campeón de la propiedad con reparto por mix y queda como fallback declarado. Los segmentos bajo el umbral de volumen se agrupan en `Otros` para la lectura, sin desaparecer del total.

- *Por qué*: una serie propiedad × segmento pequeña produce folds inestables; el fallback evita falsos ganadores.
- *Alternativa descartada*: un modelo independiente por segmento siempre — costo alto y overfitting en segmentos de pocas noches.

### 5. Revenue es un target propio con campeón propio y ADR implícito
El target de revenue usa el mismo protocolo as-of y las mismas bandas de lead, con su benchmark y su campeón por propiedad (y por segmento con las mismas guardas). El ADR se publica como `revenue / RN` (nulo si RN = 0) y se valida la consistencia `RN × ADR ≈ revenue` antes de publicar. La banda de revenue no se recorta a capacidad; su punto queda alineado al techo de RN aplicado.

- *Por qué*: el usuario necesita revenue como objetivo directo (no solo derivado), pero el negocio usa ADR y ambos deben ser coherentes.
- *Alternativa descartada*: revenue = RN × ADR derivado puro — no permite evaluar un modelo de revenue propio ni detectar cambios de mezcla tarifaria.

### 6. Mismo contrato de entregables, columnas aditivas
La tabla de forecast, el dataset Power BI y los KPIs agregan columnas/campos (`market_segment`, revenue, ADR, RevPAR) y una fila de total `ALL`; no se renombra ninguna columna existente. El reporte HTML gana una sección defensiva. El manifiesto y el registro agregan campos de forma retrocompatible (lectura con defaults).

- *Por qué*: los consumidores actuales de Power BI y del Excel de vintages no deben romperse con la migración.

## Risks / Trade-offs

- [Explosión de series por propiedad × segmento × target] → guardas de volumen mínimo, agrupamiento en `Otros`, reutilización de folds y knobs para limitar candidatos de revenue.
- [Doble conteo en Power BI si se suman la fila `ALL` y los segmentos] → fila total explícita, documentación en el dataset y medidas de ejemplo que filtran `market_segment = "ALL"`.
- [El ajuste de reconciliación distorsiona la mezcla real] → clip del factor, reporte de brecha y factor por propiedad/fecha, y preservación del orden de segmentos.
- [Revenue contaminado (impuestos, ajustes, ratecodes)] → se mantiene la exclusión aguas arriba y se define ADR = revenue/RN validado contra la lectura de negocio; las inconsistencias se reportan antes de publicar.
- [Costo de cómputo y tiempo de corrida] → benchmark por segmento solo sobre segmentos elegibles y reutilización de la grilla común del benchmark; revenue comparte folds.
- [Compatibilidad de manifiesto/registro] → campos opcionales con defaults y tests de lectura de registros previos.

## Migration Plan

1. Contrato de exportación: actualizar `README_SISTEMAS.md` y las queries (segmento en demanda/pickup; `room_revenue` ya existe). El motor acepta fuentes viejas y nuevas.
2. Implementar roles y validación de cuadre; corrida de verificación con knobs apagados must igualar la salida actual.
3. Habilitar segmentos en modo sombra (se calculan y se reportan, no se publican) y medir la brecha de reconciliación y el costo.
4. Habilitar revenue y luego la publicación por segmento tras el A/B de precisión por segmento.
5. Rollback: apagar `segments.enabled` / `revenue.enabled` restaura el comportamiento actual sin revertir código.

## Open Questions

- Umbral exacto de volumen mínimo por segmento y clip de reconciliación: se fijan con el A/B de la fase 3 (son valores de configuración, no cambian el contrato de los specs).