# Tasks - band-calibration-real-ab

## 1. Revisita del veredicto del 2026-11-09 con corridas REALES

- [x] 1.1 `scripts/ab_band_calibration.py`: comparación pareada de 3 corridas
      sobre la ventana de verificación (cobertura por propiedad, global, piso de
      seguridad y verificación de que el PUNTO no se mueve). Verificar: el script
      corre con 3 run dirs y publica el veredicto contra criterios.
- [x] 1.2 Driver de 3 brazos (A: OFF / B: asimétrico `clip: [1.0, 1.50]` /
      C: simétrico `clip: [0.60, 1.50]`), mismo corte y mismo estado de registro
      por brazo (backup/restore del registry).

## 2. Resultado y reading

Corridas: `real-20261112-1138` (A), `real-20261112-1145` (B),
`real-20261112-1152` (C). Cobertura por propiedad (nominal 80%, tol ±7.5pp):

| propiedad | A (off) | B (ensancha) | C (simétrico) |
|---|---|---|---|
| CORIN | 0.744 | 0.778 | 0.778 |
| FIESTA | 0.856 | 0.856 | 0.811 |
| LIREL | 0.956 | 0.956 | 0.822 |
| MARINA | 0.697 | 0.697 | 0.697 |
| SJOSL | 0.700 | 0.700 | 0.700 |
| VILLAS | 0.933 | 0.933 | 0.833 |
| **global** | **0.814** | **0.820** | **0.774** |
| fuera de ±7.5pp | 4 | 4 | 2 |

- criterio 1 (global en [0.78, 0.85]): **FALLA** — C baja a 0.774;
- criterio 2 (fuera de tol < control): **FALLA** — B se queda en 4;
- criterio 3 (piso 60%): OK en los tres;
- criterio 4 (el punto no se mueve): OK — WMAPE/bias idénticos.

**DECISIÓN: `interval_calibration` sigue en default OFF.** El knob no
consigue lo que se pidió: las dos propiedades que le dieron origen
(MARINA 69.7% y SJOSL 70.0%, sub-cubren) **no se mueven en ningún brazo** —
verificado comparando los semianchos publicados (max|Δp10/p90| = 0.12 y
0.00 RN respectivamente): su k > 1 del registro se pierde antes de llegar a
la banda. El brazo asimétrico (B) solo calibró a CORIN (0.744→0.778), y el
simétrico (C) calibró a CORIN, FIESTA, LIREL y VILLAS — la cobertura global
bajó a 0.774 porque estrecha a las que ya sobre-cubren.

**Lo que SÍ logró el brazo C**: las alertas de "banda mal calibrada" del
monitoreo bajan de 4 a 2 (LIREL y VILLAS dejan de estarlo). Es una mejora
real de señal de monitoreo que el criterio de cobertura global penaliza, y
queda anotada como opción de política: si el objetivo fuera limpiar
alertas, el simétrico sirve; si el objetivo es que la banda contenga el 80%
de los reales, el knob no llega a MARINA/SJOSL.

**Hallazgo de plomería (no es bug del motor)**: el k que consume la banda se
aprende del REGISTRO de la corrida anterior; el driver restauró el backup del
registry por brazo, así que los 3 brazos leyeron el mismo k previo
(`real-20261111-0842`: CORIN 1.44, SJOSL 1.34…) — exactamente lo que hace la
producción. Verificado: el motor SÍ escribe `band_calibration` al registro en
corridas evaluables (histórico: `real-20261110-1946`, `real-20261111-0842`);
el `{}` de los manifiestos de los brazos es el registro restaurado, no una
escritura perdida.

**Revisita futura (anotada, no ejecutada)**: para que el knob sirva a
MARINA/SJOSL hay que atacar el shrink/gate (`shrinkage_obs: 30` con n≈90 deja
k_eff 1.02-1.23, y `min_obs_property: 120` puede estar excluyendo justo a las
propiedades chicas), o cambiar el target a cobertura global. Requiere decisión
de política antes que de código.
