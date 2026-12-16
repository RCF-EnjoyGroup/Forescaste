# Proposal - adr-high-season-mix

## Contexto

Con los candidatos de calendario (A/B 2026-12-15) el ADR de fin de año 2025
quedó en 25.6% WMAPE con sesgo −23%; LIREL −41%. Diagnóstico del 2026-12-16
(`adr_ly_trend` fijo para todas las propiedades, mismos 10 cortes):

| Ventana | Composición por tarifa (actual) | Serie de la propiedad |
|---|---|---|
| Fin de año 2025 | 25.8% / −22.6% | 16.8% / +4.7% |
| Semana Santa 2026 | 18.1% / −17.0% | 16.6% / −9.8% |
| Control 2026 | 14.2% / −2.7% | 13.2% / −4.0% |

LIREL en fin de año: 44.2% → 16.5%. Causa: `build_adr_forecast` compone el
ADR por `ratecode` con pesos de las **últimas 8 semanas** (temporada baja). En
el pico la mezcla se desplaza a tarifas caras y los pesos fijos lo aplanan.
La serie de la propiedad del año previo ya trae esa mezcla de pico.

## Decisión (a validar con A/B)

Knob `adr.high_season_mix` en `build_adr_forecast`, solo para fechas cuya
ventana de feriado tiene clave en `adr.high_season.keys`:

- `property`: usar la serie de ADR de la propiedad del modelo operativo.
- `ly_mix`: pesos de tarifa de las ventas del año previo en las fechas
  análogas (`ly_date`).
- vacío: comportamiento actual bit a bit.

## A/B pre-registrado (`scripts/ab_adr_high_season_mix.py`)

Selección de modelos por propiedad: la del brazo D del A/B del 2026-12-15
(`outputs/ab_adr_calendar/selecciones.json`), mismas ventanas y cortes.
Brazos: D (actual), P (`property`), L (`ly_mix`). Métrica: WMAPE y sesgo de
ADR en fechas con RN real > 0.

- C1: WMAPE de ADR agregado en las ventanas de feriado mejora ≥ 15% relativo vs D.
- C2: |sesgo| de ADR en las ventanas de feriado baja vs D.
- C3: el control queda idéntico (las fechas de control no son temporada alta).
- C4: ninguna propiedad empeora más de 5 pp de WMAPE de ADR en las ventanas de feriado.

Entre brazos que cumplen gana el de menor WMAPE en feriados; empate (< 0.5 pp)
→ `property` (más simple). Si ninguno cumple, el knob queda apagado.
