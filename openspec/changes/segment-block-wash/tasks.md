# Tasks - segment-block-wash

- [x] 1.1 Diagnóstico: forecast crudo de Contract = on the books en todas las bandas (corrida real-20261216-0628); real / on the books por trimestre y banda.
- [x] 1.2 `src/forecasting/segments.py`: `block_wash_factors()` y `wash_band()` (as-of, shrink, clip).
- [x] 1.3 `scripts/ab_segment_block_wash.py` (A/B pre-registrado, 26 cortes semanales).
- [x] 1.4 Veredicto: NO se adopta (ver abajo). No se cablea en la capa de segmentos.

### Veredicto del A/B (2026-12-16)

26 cortes semanales 2026-06-15 .. 2026-12-07, estancias (corte, corte + 90],
componente aislado (forecast = on the books vs on the books × r).

| Segmento | Base | W (r ≤ 1) | M (r ≤ 1.5) | C1–C4 |
|---|---|---|---|---|
| Contract | 37.2% / +24.5% | 34.2% / +8.9% | 34.2% / +8.9% | ✗ C1 (−8% relativo, pedía −10%), ✗ C3 (VILLAS +2.0 pp) |
| Group | 26.6% / +17.3% | 24.7% / +7.0% | 25.2% / +7.7% | ✗ C1 (−7% relativo) |

Por propiedad, Contract W: LIREL 30.8% → 25.8% (sesgo +16% → +2%), SJOSL
70.0% → 70.4%, VILLAS 47.4% → 49.4%.

**C1 y C3 fallan → no se adopta.** El sesgo baja mucho (el factor corrige la
dirección), pero el error absoluto no baja lo pre-registrado: SJOSL tiene
poca historia (el encogimiento deja r ≈ 1 con real ≈ 30% del on the books) y
VILLAS mezcla bloqueos que se liberan con contratos que entran tarde.

Lectura: el sesgo del componente es positivo (+24%), mientras el sesgo
publicado de Contract en la ventana sep–dic fue −17%: el problema principal
de Contract está en la reconciliación al total (los factores de escala y el
piso de reservas reparten el ajuste entre segmentos), no solo en el
on the books. Reabrir con la reconciliación en el alcance, o para LIREL sola.
