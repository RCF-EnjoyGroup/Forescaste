# Proposal - adr-gate-high-season

## Contexto

La puerta de publicación de RR/ADR (cambio `model-adr-revenue`) mide el WMAPE
de ADR y de revenue sobre la ventana de verificación completa (~90 días). Ese
número global esconde la temporada alta: en el A/B del 2026-12-15 el ADR del
control quedó en 14.4% mientras fin de año 2025 seguía en 25.6% con sesgo de
−23%. Una corrida de diciembre puede pasar la puerta con holgura y aun así
publicar el pico de fin de año con el error más alto del año.

## Decisión

Agregar a la puerta una **ventana de temporada alta**:

- Fechas de temporada alta = días cuya ventana de feriado del calendario
  compartido de la corrida tiene clave en `adr.high_season.keys`
  (default `[fin_de_ano, semana_santa]`; cubre feriados movibles).
- Métrica = WMAPE y sesgo de ADR del modelo **operativo** de cada propiedad
  (`adr_model_by_property`) sobre las predicciones de los folds de ADR
  (4 × 90 días previos al corte) en esas fechas. Los folds tesian el año
  previo al corte, así que siempre contienen el fin de año y la Semana Santa
  anteriores, en `real` y en `--futuro` por igual (no hace falta heredar).
- La condición aplica solo si el horizonte publicado contiene fechas de
  temporada alta (`only_when_in_horizon: true`). Fuera de temporada la puerta
  no cambia.
- Falla si WMAPE ≥ `adr.high_season.adr_wmape` (default 0.30) o si no hay
  observaciones suficientes (`min_obs`, default 30): sin evidencia de
  temporada alta no se publica a ciegas su ADR.
- El manifiesto y el accuracy report declaran WMAPE, sesgo, n_obs, desglose
  por propiedad y por clave de feriado, y si la condición aplicó.

Umbral 30%: el A/B dio 23.3% agregado en feriados y 25.6% en fin de año con la
bolsa actual. 30% bloquea un retroceso al nivel previo (37.4%) sin bloquear el
estado actual. Calibrable en `config.yaml`.

## Fuera de alcance

- Mejorar el ADR de fin de año (pendiente aparte).
- Puerta de temporada alta para RN.
- Puerta por propiedad (se reporta el desglose; decide el agregado).
