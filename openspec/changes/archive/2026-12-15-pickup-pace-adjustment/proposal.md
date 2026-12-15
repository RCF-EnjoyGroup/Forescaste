# Proposal - pickup-pace-adjustment

## Contexto

La curva de pickup es ADITIVA: `forecast = libros + E[pickup restante | lead,
temporada, feriado]`, estimada con hasta 3 años de historia. Por eso no ve si
este año se reserva más lento o más rápido que el anterior. La hipótesis
(revisión del 14-dic) era que esto explica parte del error a 60–90 días
(benchmark de folds ~23–27% WMAPE), por ejemplo el sobre-pronóstico de VILLAS
a lead largo con demanda −23% YoY.

## Decisión

Agregar un knob `pickup_curve.pace_adjustment` (default OFF). Con el knob
activo, el pickup restante a leads ≥ `min_lead` se escala por el ratio
on-the-books actual / on-the-books del año previo a la misma anticipación
(corte − 364 días, ventana de leads `window`). El ratio se encoge hacia 1.0
por `weight` y se acota a `clip`. Solo se usan snapshots ≤ corte, sin
lookahead. Sin evidencia suficiente (`min_otb_ly`), el factor es 1.0.

## Criterios pre-registrados (A/B walk-forward, `scripts/ab_pickup_pace.py`)

1. C1: el WMAPE agregado (leads ≥ 30, propiedades con factor medible) baja
   al menos 0.5 pp.
2. C2: ninguna propiedad medible empeora más de 1.0 pp.
3. C3: el |bias| agregado no empeora.
4. C4: los leads < 30 quedan idénticos (control de construcción).

Se activa por defecto solo si se cumplen C1–C4.

## Limitación de datos

Los snapshots de pickup empiezan en jun-2025 (CORIN/FIESTA), sep-2025
(VILLAS) y dic-2025 (SJOSL). El ratio YoY solo es medible desde jun-2026
para CORIN, FIESTA, LIREL y MARINA. VILLAS y SJOSL no son evaluables
todavía.
