# Tasks - source-exclude-complimentary

## 1. Contrato de exportación (README_SISTEMAS.md)

- [x] 1.1 Query 1 (demanda): anti-join `NOT EXISTS` contra `enjoy_segment`
  excluyendo `market_segment_description = 'Complimentary'`, con alias `f`
  y comentario del patrón (no LEFT JOIN, no INNER JOIN).
- [x] 1.2 Query 2 (pickup): misma exclusión, con el motivo (demanda y libros
  miden la misma población).
- [x] 1.3 Nota 7 en "Notas importantes": patrón correcto, spot check del
  valor exacto del segmento, impacto (historia baja ligeramente; métricas se
  recalculan; re-exportar demanda y pickup JUNTOS).
- [x] 1.4 Checklist de verificación: ítem de re-exportación conjunta.
- [x] 1.5 Encabezado: versión v0.6.0 (2026-11-17) con changelog.

## 2. Spec

- [x] 2.1 Delta de `openspec/specs/data-ingestion/spec.md`: requirement de
  población de la fuente definida en la extracción (escenarios: exclusión en
  demanda y pickup, filas con segmento sin mapeo se conservan, capacidad sin
  cambio).

## 3. Operativo (Sistemas)

- [ ] 3.1 Sistemas confirma el valor exacto del segmento con el spot check
  (variantes de escritura) y re-exporta `demand_daily.csv` +
  `pickup_by_lead.csv` con la exclusión.
- [ ] 3.2 Corrida de verificación post re-export: métricas históricas
  recalculadas sobre la nueva población; comparar WMAPE/bias vs la corrida
  previa y registrar el delta en el manifiesto/nota.
