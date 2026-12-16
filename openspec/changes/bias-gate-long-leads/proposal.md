# Proposal - bias-gate-long-leads

## Contexto

Horizonte de 60–90 días (corrida real-20261216-0628): WMAPE 11.6% a 60–89 y
14.0% a 30–59, sesgo −6% en ambas; CORIN 61–90 días 21% (sesgo −14%),
SJOSL 37%, VILLAS 19%. La corrección de sesgo por (propiedad, banda de lead)
quedó bloqueada en CORIN 30–59 y 60+, FIESTA 14–29 y 30–59, SJOSL 30–59 y
MARINA 30–59 por el gate de consistencia: con 4 folds, el sesgo debe tener
el mismo signo en ≥ 75% (3 de 4). Todas esas celdas están en 50% (2 de 4).

Antecedentes: celdas estacionales (2026-10-30) y corrección de nivel por
drift (2026-11-05) fueron negativas; `fold_recency_decay: 0.7` (2026-11-05)
no dañó a nadie pero no cumplió la mejora estricta en un A/B de un solo corte.

## Decisión (a validar con A/B)

Exponer `monitoring.bias_correction.min_consistency` (hoy fijo en 0.75) y
evaluar, contra la configuración actual:

- `C50`: `min_consistency: 0.5` (el empate 2–2 deja de bloquear; el
  shrinkage y el clip siguen operando).
- `R07`: `fold_recency_decay: 0.7` (el fold reciente pesa más en el sesgo y
  en la votación).
- `C50R07`: ambos.

## A/B pre-registrado (`scripts/ab_bias_gate_long_leads.py`)

Walk-forward de 4 ventanas sin lookahead: cortes T = 2025-12-15,
2026-03-15, 2026-06-13, 2026-09-11. Para cada T, los factores salen de los
folds de selección as-of T (4 × 90 d) con el modelo operativo seleccionado
as-of T (`select_per_property`, sin histéresis ni blend), y se aplican a las
predicciones del mismo modelo para (T, T+90], que son el último fold del
benchmark as-of T+90. Reales hasta 2026-12-14.

- C1: WMAPE agregado a leads 30–89 baja ≥ 0.5 pp vs base.
- C2: WMAPE agregado (todos los leads) no sube más de 0.1 pp.
- C3: ninguna propiedad empeora más de 1.0 pp a leads 30–89.
- C4: |sesgo| agregado a leads 30–89 no empeora.

Entre brazos que cumplen gana el de menor WMAPE a 30–89; empate (< 0.2 pp)
→ el de menos cambios (R07 o C50 antes que C50R07). Si ninguno cumple, no
cambia nada.
