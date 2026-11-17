# Proposal - source-exclude-complimentary

## Contexto

El negocio indica que la población de los datos fuente debe excluir el
segmento `Complimentary` (habitaciones de cortesía): no son demanda
operativa. La exclusión vive en la EXTRACCIÓN (los 3 queries de agregación
de `README_SISTEMAS.md` que Sistemas ejecuta para exportar los CSV) — el
motor no cambia: sigue leyendo los mismos 3 archivos.

El query sugerido inicialmente tenía dos trampas que este cambio corrige:

1. `LEFT JOIN enjoy_segment s ON f.eh_segment = s.eh_segment AND
   s.market_segment_description <> 'Complimentary'` — en un LEFT JOIN, la
   condición extra del `ON` solo afecta qué columnas de `s` se adjuntan;
   TODAS las filas de la izquierda se conservan. No excluye nada.
2. Un `INNER JOIN` equivalente sí excluye, pero además tiraría las filas
   cuyo `eh_segment` no existe en `enjoy_segment` (silenciosamente).

## Decisión

Anti-join con `NOT EXISTS` en los Queries 1 (demanda) y 2 (pickup):

```sql
AND NOT EXISTS (
    SELECT 1 FROM enjoy_segment AS s
    WHERE s.eh_segment = f.eh_segment
      AND s.market_segment_description = 'Complimentary'
)
```

- Conserva las filas con segmento sin mapeo (solo se cae lo confirmado).
- Aplica a demanda Y pickup: ambos deben medir la misma población o la
  conversión libro→real queda sesgada.
- No aplica al Query 3 (capacidad): lee `public.enjoy_inventory`, sin
  segmentos.
- Spot check documentado para confirmar el valor exacto del segmento antes
  de aplicar (variantes de escritura).

## Impacto

- Al re-exportar la historia completa, demanda y pickup bajan ligeramente;
  las métricas históricas del motor (backtests, folds, selecciones) se
  recalculan sobre la nueva población en la siguiente corrida.
- `demand_daily.csv` y `pickup_by_lead.csv` deben re-exportarse JUNTOS.
- `capacity_daily.csv` y `events.csv` sin cambios.
- El motor no requiere cambios de código: la exclusión es previa a la
  ingesta.
