# Proposal - powerbi-consolidated-store

## Contexto

Cada corrida escribe su propio `powerbi/` (forecast, accuracy, pickup,
model, segment) dentro de `outputs/runs/<run_id>/`. Para Power BI eso obliga
a reconectar una carpeta nueva en cada corrida, el total (fila ALL) y el
desglose por segmento viven en archivos distintos, el real solo existe para
la ventana evaluada y no hay forma de comparar el forecast de un corte contra
el de otro. Rigoberto pidió (2026-12-16) una estructura consolidada con on the
books, real y forecast por día, segmento y propiedad, en CSV.

## Decisión

Un **modelo estrella acumulativo** en una carpeta fija (`outputs/powerbi/`,
configurable en `monitoring.powerbi_store_path`), actualizado al final de
cada corrida de `run_real` (real y `--futuro`):

| Archivo | Grano | Actualización |
|---|---|---|
| `fact_forecast.csv` | corrida × propiedad × fecha de estancia × segmento | se agregan las filas de la corrida (reemplaza el mismo `run_id`) |
| `fact_real.csv` | propiedad × fecha × segmento: RN y revenue reales | se reescribe completo desde la fuente de demanda |
| `fact_capacidad.csv` | propiedad × fecha | se reescribe completo |
| `fact_precision.csv` | corrida × nivel (global, propiedad, banda de lead) | se agregan las filas de la corrida |
| `dim_fecha.csv` | fecha: día de semana, mes, año, feriado, ventana de feriado | se reescribe |
| `dim_propiedad.csv` | propiedad: modelo de RN y de ADR de la última corrida | se reescribe |
| `dim_segmento.csv` | segmento | se reescribe |

Reglas:
- `fact_forecast` guarda solo filas de segmento (o una fila `Total` si la
  corrida no publica segmentos), nunca la fila ALL: Power BI suma el total y
  no se cuenta doble. La capacidad no va en el hecho de forecast (no es
  sumable por segmento) sino en `fact_capacidad`.
- On the books (`otb_rn`) es el `current_booked_rn` al corte; on the books de
  revenue no existe en las fuentes.
- Revenue y ADR se guardan como se publicaron: vacíos si la puerta no pasó.
- `ultima_corrida` marca la corrida más reciente de cada modo para filtrar por
  defecto en los visuales.
- El real se separa del forecast para que se actualice solo a medida que pasan
  las fechas, sin reescribir corridas viejas.
- Historia del real y capacidad: desde 2 años antes del primer corte del
  almacén.

El `powerbi/` por corrida se mantiene como auditoría en esta etapa.

## Fuera de alcance

- Parquet (más adelante, si el volumen lo pide).
- Plantilla `.pbix`/`.pbip` del dashboard.
