# Tasks - adr-high-season-mix

- [x] 1.1 Diagnóstico: composición por tarifa vs serie de propiedad en las ventanas del A/B (2026-12-16).
- [x] 1.2 `src/forecasting/adr_model.py`: `high_season_keys` / `high_season_mode` (`property`, `ly_mix`), default apagado bit a bit, reporte `high_season`.
- [x] 1.3 `scripts/ab_adr_high_season_mix.py` y veredicto con C1–C4.
- [x] 1.4 Config `adr.high_season_mix` y cableado en `runner.py` (y en la medición de folds si aplica).
- [x] 1.5 Tests: default bit a bit, solo fechas de temporada alta cambian, sin lookahead en `ly_mix`.
- [x] 1.6 Suite completa en verde.

### Veredicto del A/B (2026-12-16)

`scripts/ab_adr_high_season_mix.py`, 10 cortes, salida en
`outputs/ab_adr_high_season_mix/`. WMAPE / sesgo de ADR:

| Brazo | Feriados | Fin de año 2025 | Semana Santa 2026 | Control | C1–C4 |
|---|---|---|---|---|---|
| D actual | 23.3% / −21.3% | 25.6% / −23.0% | 17.8% | 14.4% | — |
| **P serie de propiedad** | **16.9% / −10.8%** | **17.7% / −11.3%** | **15.2%** | **14.4%** | ✓ |
| L mezcla del año previo | 24.7% / −22.2% | 24.8% | 24.5% | 14.4% | ✗ (C1, C2, C4) |

Por propiedad en feriados (D → P): CORIN 14.4% → 14.4%, FIESTA 10.5% → 7.1%,
LIREL 34.5% → 20.0%, MARINA 20.1% → 20.0%, SJOSL 36.1% → 24.3%, VILLAS
27.0% → 25.1%. Ninguna empeora. **Default `adr.high_season_mix: property`.**

Nota: las predicciones de folds de ADR (puerta de temporada alta) ya usan la
serie de la propiedad, así que la puerta mide el mismo camino que ahora opera.
Pendiente: el sesgo de fin de año sigue en −11% (MARINA, VILLAS, SJOSL usan
modelos sin calendario: ets/sarimax/seasonal_naive).
