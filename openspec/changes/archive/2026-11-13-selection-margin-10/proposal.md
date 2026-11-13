# Proposal - selection-margin-10

## Contexto

La selección por propiedad (`select_per_property`) permite que una propiedad
opere un modelo distinto al campeón global cuando su evidencia out-of-sample
lo justifica. Con el margen de materialidad en **5%** (`PROPERTY_OVERRIDE_MARGIN
= 0.05`), el caso FIESTA del 11→12-nov (`real-20261112-1235`) cruzó el umbral:
el ganador as-of `seasonal_naive` superó al incumbente `lightgbm` con ratio
0.924 (< 0.95) y el motor cedió correctamente según la regla.

El notebook `notebooks/validacion_seleccion.ipynb` (13-nov) audita el caso:

- **Fidelidad**: el recomputo de folds as-of reproduce la decisión histórica
  (6/6 propiedades) y el build contrafactual reproduce el reporte publicado
  con diferencia **0.00 pp**.
- **Evidencia marginal**: el ranking NO cruza entre cortes (un día antes el
  ratio era 0.963 > 0.95) — el flip es un cruce gradual de umbral sobre
  evidencia ruidosa: 4 folds donde los tres primeros candidatos caben en
  0.7 pp de composite, y cuya ventana (ago-2025 → ago-2026) no incluye el
  régimen actual (+13.9% YoY en FIESTA).
- **Costo realizado** (misma ventana, mismo pipeline): el cambio costó
  **+3.72 pp** de WMAPE y **−8.84 pp** de sesgo ≈ **~1,235 RN** de error
  extra en la propiedad con el 69% del volumen. El caso MARINA (−2.13 pp)
  fue bueno: el churn no es intrínsecamente malo — el problema es cambiar
  por ruido.
- **Veredicto pre-registrado**: P1 (margen 10%) cumple 3 de 4 criterios —
  única política que habría evitado el cambio de FIESTA (C1), sin degradar
  el portafolio (C2: 11.65% vs 14.20%, 2.55 pp de MEJORA; sesgo +1.8% vs
  −4.25%) ni elegir modelos peores que el campeón global (C4). No cumple
  C3 (churn 2 vs 2 del control): con solo dos cortes simulados el churn es
  métrica débil.
- **P2 (ponderar folds recientes) NO resuelve el caso**: el fold más
  reciente es justamente donde `seasonal_naive` gana — ponderar recencia
  refuerza al modelo equivocado.

## Decisión

Subir el margen de materialidad del override por propiedad de **0.05 a
0.10** (una constante en `src/evaluation/selection.py`), con comentario de
evidencia. La revisión operativa es en corridas reales: si un override que
el margen de 10% bloquea resulta bueno en la ventana verificada, se
documenta y se revisa el default.

## Cambios

1. `src/evaluation/selection.py`: `PROPERTY_OVERRIDE_MARGIN` 0.05 → 0.10
   con comentario de evidencia del notebook.
2. `openspec/specs/forecasting/spec.md`: scenario "Override exige margen de
   materialidad" actualizado a default 10% con la evidencia.
3. Tests ajustados al nuevo margen: `tests/test_bias_correction.py`
   (`test_incumbente_reemplazado_con_ventaja_material`: ventaja −20% WMAPE)
   y `tests/test_evaluation.py` (`test_override_por_propiedad_exige_margen_material`:
   ganador 15% mejor supera el margen con holgura).
4. Notebook `notebooks/validacion_seleccion.ipynb` + constructor
   `scripts/build_validacion_seleccion.py`: evidencia completa del análisis.

## Impacto

- El margen afecta solo al override por propiedad (no al campeón global ni
  a la línea de promedios de folds): dentro del margen la propiedad retiene
  al incumbente/campeón global y la retención queda documentada en el
  fallback con los scores.
- Comportamiento esperado en corridas: menos overrides marginales; los
  cambios con ventaja clara (> 10% relativo) siguen operando.
- Sin cambios en métricas, bandas, ni corrección de bias.
