# Tasks - pickup-pace-adjustment

- [x] 1.1 `src/forecasting/core.py`: `PACE_DEFAULTS` y `pace_factor()` (ratio YoY as-of, shrink y clip). `FittedCandidate.pace_factor`/`pace_min_lead`. `_fit_pickup` calcula el factor y `predict_candidate` escala solo el pickup restante a leads ≥ `min_lead` (sin tocar libros ni cold start).
- [x] 1.2 `src/config.py`: `pickup_curve.pace_adjustment` en la lista blanca. `config.yaml`: knob con default `enabled: false`.
- [x] 1.3 `tests/test_pace_adjustment.py` (6 casos): ratio y factor, clip, sin lookahead, sin evidencia neutro, default OFF bit a bit y escala solo el pickup restante a lead largo.
- [x] 1.4 `scripts/ab_pickup_pace.py`: A/B walk-forward con los criterios pre-registrados.
- [x] 1.5 Veredicto y default.

### Veredicto del A/B (2026-12-15)

14 cortes semanales (2026-06-15 .. 2026-09-14), horizonte 90d, leads ≥ 30,
propiedades medibles CORIN, FIESTA, LIREL y MARINA (n=3,410):

| | WMAPE | bias |
|---|---|---|
| OFF | 18.70% | −0.45% |
| ON (weight 0.5) | 19.09% | −0.70% |

Por propiedad, con ON empeoran las cuatro: CORIN 20.1%→21.8%, FIESTA
18.2%→18.5%, LIREL 18.9%→19.3% y MARINA 41.6%→41.8%. También empeoran las
tres bandas de lead (30-59, 60-89 y 90+).

**C1 FALLA, C2 FALLA (CORIN +1.7 pp), C3 FALLA, C4 OK → default `enabled: false`.**

Lectura: con ~1 año de snapshots, la curva aditiva ya refleja
esencialmente el ritmo del año anterior, y el ratio YoY de libros a 30–90
días no predice el pickup restante (en CORIN el factor osciló entre 0.88
y 1.25 entre cortes semanales). La maquinaria queda como knob. Se puede
reabrir cuando VILLAS y SJOSL tengan ≥ 1 año de snapshots, o con una señal
de ritmo a 7–14 días.
