# adr-modeling - delta

## ADDED Requirements

### Requirement: Mezcla de tarifas en temporada alta
El sistema SHALL evitar que la mezcla reciente de tarifas (temporada baja) aplane el ADR de temporada alta: en las fechas cuya ventana de feriado tiene clave en `adr.high_season.keys`, el ADR SHALL salir de la serie de la propiedad del modelo operativo cuando `adr.high_season_mix` es `property`.

#### Scenario: Fechas de temporada alta
- **WHEN** existe `rate_mix.csv` y el horizonte incluye fechas de fin de año o Semana Santa
- **THEN** esas fechas usan la serie de ADR de la propiedad; el resto del horizonte sigue con la composición por tarifa con pesos recientes
- **THEN** el reporte de la corrida declara el modo y las propiedades afectadas en `adr_source.high_season`

#### Scenario: Knob apagado
- **WHEN** `adr.high_season_mix` está vacío
- **THEN** el forecast de ADR es bit a bit el anterior

#### Scenario: Evidencia del default
- **THEN** el default `property` queda fijado por el A/B del 2026-12-16 (`scripts/ab_adr_high_season_mix.py`): WMAPE de ADR en feriados 23.3% → 16.9%, sesgo −21.3% → −10.8%, fin de año 25.6% → 17.7%, control idéntico; `ly_mix` falló C1, C2 y C4
