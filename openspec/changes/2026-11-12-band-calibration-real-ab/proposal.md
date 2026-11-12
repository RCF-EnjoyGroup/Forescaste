# Proposal - band-calibration-real-ab

## Contexto

El knob `monitoring.interval_calibration` (openspec 2026-11-09) quedó en
default OFF con un veredicto NEGATIVO obtenido por **replay in-sample**:
llevar cada propiedad al 80% nominal empeoraba la cobertura global (78.1%
control vs 74.2-77.6%) porque dos propiedades ya sobre-cubren 93-96% y el
target por propiedad las estrecha de más. La nota de aquel A/B dejó
anotado que "el target correcto sería global o con costo asimétrico" y que
la maquinaria quedaba para revisita.

La pregunta que motiva esta revisita es la misma de la palanca larga:
**¿cómo hacemos confiable el forecast a más de 60 días?** Ahi la banda
P10-P90 ES el entregable (el punto es dirección, no compromiso), y la
cobertura outside de tolerancia está en 4 de 6 propiedades — MARINA 69.7%
y SJOSL 70.0% sub-cubren justo donde la banda más se necesita.

## Propuesta

Re-correr el A/B con **corridas reales completas** (no replay), 3 brazos
sobre el mismo corte (2026-08-12) y el mismo estado de registro:

- **A (control)**: `enabled: false` — el default actual.
- **B (asimétrico)**: `clip: [1.0, 1.50]` — solo ENSANCHA donde la
  propiedad sub-cubre. El sub-cubrimiento es el modo de fallo peligroso
  (el negocio se sorprende); el sobre-cubrimiento es conservador.
- **C (simétrico)**: `clip: [0.60, 1.50]` — el knob original, ambas
  direcciones.

Criterios pre-registrados:
1. cobertura global en [0.78, 0.85] (no bajar del nominal-2pp);
2. propiedades fuera de ±7.5pp estrictamente menos que el control (4/6);
3. ninguna propiedad baja de 60% de cobertura (piso de seguridad);
4. el PUNTO no se mueve (WMAPE/bias idénticos — la banda no toca el punto);
5. ante empate B vs C, gana B por costo asimétrico.

**Non-goals**: no se cambia el aprendizaje (sigue siendo del registro, no
de los folds), no se tocan los residuos, no se recalibra el punto. Si el
veredicto es negativo otra vez, el knob queda documentado con evidencia
real — que es el objetivo de esta revisita.

## Impact

- **Código**: `scripts/ab_band_calibration.py` (nuevo).
- **Comportamiento observable**: ninguno si el veredicto es negativo; si
  fuera positivo, el default de `interval_calibration` en `config.yaml`.
