## Context

Ver `proposal.md` para la motivación. Estado real del motor al proponer este cambio:

- `segments.enabled=true`, `publish=true`; `revenue.enabled=false` por decisión de 2026-12-09.
- Room Revenue se pronostica hoy como target directo con `ADR = revenue / RN` derivado; en sombra dio WMAPE 22.7% de revenue y 58.0% de ADR con sesgo +39.9% (`real-20261209-1201`).
- Las fuentes reales ya traen `market_segment` y `room_revenue` agregados por propiedad/fecha/segmento; `ratecode` existe en la tabla cruda pero no se exporta al motor.
- La jerarquía por segmento ya reconcilia al total y la puerta de publicación es un concepto nuevo: hoy no existe ningún gate que condicione la publicación de revenue.

## Goals / Non-Goals

**Goals:**
- Separar el ADR del error de RN con un modelo propio, features de mix y banda.
- Medir y publicar revenue solo con evidencia out-of-sample; el modo sombra acumula esa evidencia.
- Mantener la consistencia `RN × ADR = revenue` y la reconciliación por segmentos.

**Non-Goals:**
- Pricing prescriptivo, optimización de tarifas ni elasticidad precio-demanda.
- Cambiar el forecast de RN, su campeón ni la reconciliación de segmentos.
- Hacer obligatoria la exportación de ratecode: es opcional y su ausencia queda declarada.

## Decisions

### 1. ADR como target, revenue como producto
Se modela ADR con su propio benchmark y banda; revenue se calcula como `RN publicado × ADR modelado`.

- *Por qué*: el error de ADR hoy (58%) no puede corregirse mejorando RN (10%); separar targets permite atacar la causa.
- *Alternativa descartada*: seguir pronosticando revenue directo y derivar ADR — preserva el sesgo de mezcla actual.

### 2. Banda compuesta por producto de percentiles
La banda de revenue es el producto de los percentiles de RN y ADR del mismo orden, con p50 anclado al punto publicado.

- *Por qué*: conserva la monotonía y la identidad `RN × ADR = revenue` sin re-entrenar un modelo de revenue.
- *Alternativa descartada*: bandas independientes de revenue — rompería la consistencia con el punto publicado.

### 3. Puerta de publicación con defaults conservadores
WMAPE ADR < 25% y revenue < 20% (15% hasta el 2026-12-15) en ventana de verificación, con n mínimo por propiedad; mientras no se cumpla, los campos son `null` y el manifiesto declara la métrica fallida.

- *Por qué*: la decisión de 2026-12-09 fijó esos umbrales; publicar con 58% de error en ADR sería engañoso.
- *Alternativa descartada*: publicar con advertencia — los consumidores de Power BI no distinguen un dato de baja calidad de uno bueno.

### 4. Mix tarifario opcional, decomposable
Sistemas puede exportar un agregado de `ratecode`/tipo de habitación por propiedad, fecha y segmento; sin él, el ADR usa segmento, calendario, pickup e histórico. La detección es por rol y la fuente se declara en el manifiesto.

- *Por qué*: la causa probable del sesgo de ADR es mezcla tarifaria, pero bloquear el trabajo esperando la exportación retrasaría la evidencia.
- *Alternativa descartada*: exigir la fuente desde el inicio — retrasa el diagnóstico y rompe la compatibilidad con exports actuales.

### 5. Backtest y drift por ADR
El backtest T-90..T-1 incluye ADR con la misma rejilla y el registro guarda campeón y métricas de ADR; el drift de mix usa guarda de volumen.

- *Por qué*: sin memoria entre corridas no se puede saber si el ADR mejora o cambia de régimen.

## Risks / Trade-offs

- [ADR con menos observaciones independientes que RN] → lags/rolling as-of, guarda de volumen y fallback al campeón de la propiedad.
- [Cambios de mezcla sin export de tarifa] → la fuente opcional se declara ausente; si la puerta no se supera, se investiga primero la mezcla.
- [Producto de bandas más ancho que bandas independientes] → es el costo de la consistencia; se reporta la cobertura empírica.
- [Consumidores que asumen `null` en revenue] → la publicación es explícita y **BREAKING**; se documenta en `README_SISTEMAS.md`.

## Migration Plan

1. Modo sombra por defecto: `revenue.enabled=false` en config; `--revenue` calcula y reporta sin publicar.
2. Implementar features y campeón de ADR con las fuentes actuales; medir la puerta en ventana de verificación.
3. Si la puerta no se supera, incorporar la exportación opcional de tarifa y repetir el A/B.
4. Si se supera, documentar la decisión, encender `revenue.enabled=true` y publicar con el sello de versión en el manifiesto.
5. Rollback: apagar `revenue.enabled` vuelve a `null` en los entregables sin revertir el modelo de RN.

## Open Questions

- ¿Sistemas puede exportar `ratecode`/tipo de habitación agregado por propiedad/fecha/segmento? Es deferible: la fase con fuentes actuales no depende de ello; se decide antes de la fase 3.