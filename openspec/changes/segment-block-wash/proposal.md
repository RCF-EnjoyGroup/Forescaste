# Proposal - segment-block-wash

## Contexto

El segmento Contract es el más débil de RN (ventana sep–dic 2026: WMAPE
43%, sesgo −17%). En la corrida del 2026-12-16 el forecast crudo de Contract
es **idéntico al on the books** en todas las bandas de lead: la curva de
pickup no espera pickup adicional y el piso de reservas del segmento impide
bajar del on the books. Pero los bloqueos de contrato se liberan antes de la
llegada. Desde 2025-T2 (los datos previos son de otro régimen, con
liberaciones de 40–80%), real / on the books de LIREL Contract es ≈ 1.00 a
0–7 días y ≈ 0.80–0.85 a 31–90 días. El exceso forzado en Contract se
descuenta en la reconciliación de los demás segmentos (Transient −8.5%).

## Decisión (a validar con A/B)

Factor de liberación por (propiedad, segmento, banda de lead) para los
segmentos de bloqueo configurados (`segments.block_wash.segments`):

`r = Σ real / Σ on the books` sobre los snapshots ≤ corte de estancias en
los 365 días previos al corte (as-of, sin lookahead), encogido hacia 1.0 con
`n / (n + shrinkage)` y acotado a `clip`. El forecast crudo del segmento
resta la liberación esperada (`on the books × (1 − r)`) y el piso de
reservas del segmento pasa a `on the books × r`. Con `r ≥ 1` no cambia nada
(variante W) o se escala hacia arriba (variante M).

## A/B pre-registrado (`scripts/ab_segment_block_wash.py`)

Componente aislado: forecast de segmento = on the books (lo que opera hoy
para Contract) vs on the books × r. 26 cortes semanales 2026-06-15 ..
2026-12-07, estancias (corte, corte + 90], real conocido ≤ 2026-12-14.
Segmentos evaluados: Contract y Group.

- C1: WMAPE de Contract agregado baja ≥ 10% relativo vs base.
- C2: |sesgo| de Contract baja.
- C3: ninguna propiedad empeora más de 2 pp en Contract.
- C4: la banda 0–14 días no empeora más de 0.5 pp.

Group se adopta solo si cumple los mismos criterios por su cuenta. Entre W y
M gana la de menor WMAPE; empate (< 0.5 pp) → W.
