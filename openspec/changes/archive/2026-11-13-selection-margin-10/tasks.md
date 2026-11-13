# Tasks - selection-margin-10

## 1. Evidencia (notebook)

- [x] 1.1 `notebooks/validacion_seleccion.ipynb` (constructor
  `scripts/build_validacion_seleccion.py`): §1 auditoría de churn (FIESTA y
  MARINA 5 cambios cada una pre-histéresis, permanencia media 4 días;
  post-histéresis 1 cambio por propiedad), §2 anatomía del caso FIESTA
  (recomputo as-of reproduce la decisión; ranking NO cruza entre cortes;
  fold empujón = fold 2), §3 regret en misma ventana con build contrafactual
  fiel (0.00 pp vs reporte publicado: FIESTA +3.72 pp WMAPE / −8.84 pp sesgo
  ≈ ~1,235 RN; MARINA −2.13 pp), §4 simulación de políticas (P0..P5), §5
  veredicto pre-registrado (P1 margen 10% cumple 3/4 criterios; P2 folds
  recientes refuerza al modelo equivocado).
- [x] 1.2 Cache de folds as-of y builds contrafactuales en
  `outputs/validacion_seleccion/cache/` para re-ejecutar en segundos.

## 2. Cambio del margen

- [x] 2.1 `src/evaluation/selection.py`: `PROPERTY_OVERRIDE_MARGIN`
  0.05 → 0.10 con comentario de evidencia (caso FIESTA ratio 0.924, +3.72 pp
  / −8.84 pp ≈ ~1,235 RN; portafolio 11.65% vs 14.20%).
- [x] 2.2 `openspec/specs/forecasting/spec.md`: scenario "Override exige
  margen de materialidad" → default 10% con evidencia.

## 3. Tests

- [x] 3.1 `tests/test_bias_correction.py::test_incumbente_reemplazado_con_ventaja_material`:
  wmape_b 0.090 → 0.080 (−20% WMAPE, ventaja sobre el ruido de 4 folds).
- [x] 3.2 `tests/test_evaluation.py::test_override_por_propiedad_exige_margen_material`:
  ganador 15% mejor (0.085 vs 0.100) supera el margen 10% con holgura;
  2% mejor sigue retenido.
- [x] 3.3 Suite completa verde: `python -m pytest -q` (510 passed, 1 skipped).

## 4. Revisión operativa

- [x] 4.1 Criterio de revisión documentado en el código: si un override que
  el margen de 10% bloquea resulta bueno en la ventana verificada, se
  documenta y se revisa el default (en próximas corridas reales).
- [ ] 4.2 Monitoreo en las próximas corridas reales: confirmar que los
  overrides restantes siguen con ventaja clara y que el WMAPE/sesgo de las
  propiedades con retención no se degrada.
