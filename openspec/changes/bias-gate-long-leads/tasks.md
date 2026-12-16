# Tasks - bias-gate-long-leads

- [x] 1.1 Diagnóstico: celdas de corrección bloqueadas por consistencia 50% (2 de 4 folds) en CORIN, FIESTA, SJOSL y MARINA (real-20261216-0628).
- [x] 1.2 `scripts/ab_bias_gate_long_leads.py`: A/B walk-forward pre-registrado, 4 ventanas, brazos base / C50 / R07 / C50R07.
- [x] 1.3 Veredicto: NO se adopta ninguno. No se expone `min_consistency` en config (sin cambio de código de producción).

### Veredicto del A/B (2026-12-16)

4 ventanas (T, T+90] con T = 2025-12-15, 2026-03-15, 2026-06-13 y 2026-09-11,
modelo operativo seleccionado as-of T, sin blend ni histéresis.

| Brazo | WMAPE total | WMAPE 30–89 | Sesgo 30–89 | C1–C4 |
|---|---|---|---|---|
| base (0.75, decay 1.0) | 13.32% | 15.77% | −2.0% | — |
| C50 | 13.21% | 15.63% | −2.7% | ✗ C1 (−0.14 pp, pedía −0.5), ✗ C4 |
| R07 | 13.37% | 15.93% | −2.3% | ✗ C1, ✗ C4 |
| C50R07 | 13.30% | 15.82% | −2.5% | ✗ C1, ✗ C4 |

**Ningún brazo cumple → sin cambios.** En el promedio de 4 ventanas el sesgo
a 30–89 es solo −2% (el −6% de sep–dic 2026 es de esa ventana) y el error a
lead largo es dispersión, no sesgo corregible: abrir el gate mueve el WMAPE
0.1 pp. El gate de consistencia está haciendo su trabajo. Lo que queda es
nivel (opción B: piso de nivel estacional con el año previo cuando hay poco
en libros), no corrección de sesgo.
