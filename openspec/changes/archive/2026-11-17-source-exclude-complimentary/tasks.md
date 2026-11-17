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

- [x] 3.1 Sistemas re-exporta los tres agregados con la población nueva:
  `demand_daily.csv` (14,057 filas, 2013-09-23 → 2026-11-16, columnas
  exactas, sin duplicados ni negativos), `pickup_by_lead.csv` (1.28M filas,
  0 leads negativos) y `capacity_daily.csv` (39,514 filas, sin duplicados).
  Exclusión verificada en demanda: oct-2026 FIESTA −0.5%, CORIN −9%,
  LIREL −16%, MARINA −18%, VILLAS −29%, SJOSL −31% vs el real conocido
  (coherente con el conteo de cortesía). NOTA: incidente intermedio — el
  resultado del spot check se guardó por error como `demand_daily.csv`; el
  loader lo detectó ruidosamente (SchemaDetectionError) y se re-exportó.
- [x] 3.2 Corrida de verificación post re-export (`real-20261117-1051`,
  corte 2026-08-18, horizonte 90d, n=539, criterios TODO OK, 21.5 min).
  Comparación vs `real-20261116-1139` (población vieja):

  | propiedad | WMAPE viejo | nuevo | Δ | bias viejo | nuevo |
  |---|---|---|---|---|---|
  | FIESTA | 10.68% | 10.89% | +0.21 | −9.22% | −9.36% |
  | LIREL | 14.10% | 14.25% | +0.15 | +1.18% | −1.63% |
  | VILLAS | 22.05% | 21.36% | **−0.68** | +13.27% | **+2.97%** |
  | CORIN | 25.93% | 25.03% | −0.90 | −17.71% | −16.88% |
  | MARINA | 36.37% | 41.85% | **+5.48** | −20.33% | −23.96% |
  | SJOSL | 41.97% | 43.01% | +1.04 | +12.41% | +16.26% |
  | **global** | **14.80%** | **14.40%** | **−0.40** | −5.18% | **−7.25%** |

  Lectura: el cambio de población NO rompió nada — WMAPE global mejora
  0.40 pp y el sesgo de VILLAS casi desaparece (+13.3% → +3.0%). MARINA
  (+5.5 pp) y SJOSL (+1.0 pp) se degradan como se anticipó: perdieron
  ~46%/~31% de su población (cortesía), menos señal vendible; son
  propiedades chicas donde el WMAPE ya era alto. El sesgo global empeora a
  −7.25% (sub-estima): las celdas de corrección de bias se re-aprenden en
  las próximas corridas — monitorear. Caveats: la comparación no es A/B
  puro (ventana +1 día, re-selección con histéresis; FIESTA opera
  seasonal_naive retenido como incumbente, el resto pickup_curve).

### Veredicto (2026-11-17)

La exclusión de Complimentary quedó operativa y el motor se adaptó sin
cambios de código. **Confirmado por Sistemas (17-nov): `pickup_by_lead.csv`
se exportó con el Query 2 v0.6.0** — demanda y pickup miden la misma
población, la conversión libro→real queda balanceada. Pendiente de
monitoreo: sesgo global −7.25% y el WMAPE de MARINA/SJOSL en las próximas
corridas.
