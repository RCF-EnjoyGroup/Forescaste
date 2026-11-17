# Guía para Sistemas — Exportación de Agregados para Forecasting

**Para:** equipo de sistemas / base de datos
**Proyecto:** Pronóstico de Room Nights — Enjoy Costa Rica
**Versión:** 2026-11-17 (v0.6.0)

> v0.6.0 — los segmentos no operativos (`Complimentary`) se excluyen en la
> extracción, en demanda y pickup por igual (anti-join contra
> `enjoy_segment`; ver Notas 7). v0.5.0 — sincronizado con el código: rutas
> reales de `config.yaml` (`data.sources`), comando de ejecución
> `python -m src.forecasting.run_real` (con los modos verificación y
> `--futuro`) y checklist ajustado a lo que el loader realmente valida.

---

## Resumen en una frase

El pipeline de pronóstico **no accede a las tablas crudas** — las ~14M de filas de
snapshots se quedan en la base. Sistemas ejecuta **3 queries de agregación** y
exporta **3 archivos CSV**; el notebook de analítica consume esos archivos sin
ningún cambio de código.

---

## Las 3 Queries

Ejecutar cada query y exportar el resultado como CSV (UTF-8, fechas `YYYY-MM-DD`).

### Query 1 — Demanda realizada (el TARGET del pronóstico)

Exportar como **`demand_daily.csv`**:

```sql
SELECT
    f.property,
    f.stay_date,
    SUM(f.rooms) AS rooms_sold,
    SUM(CAST(REPLACE(f.room_revenue, ',', '.') AS DOUBLE PRECISION)) AS room_revenue
FROM staging.enjoy_fac_hotel AS f
WHERE f.snap_flag = 0
  AND f.property_type not like 'MARINA'
  AND COALESCE(f.ratecode, '') NOT IN ('SYSTEM_ADJUST')
  AND f.rooms IS NOT NULL
  -- segmentos no operativos fuera (v0.6.0): anti-join — NO usar INNER JOIN
  -- (tiraría filas con eh_segment sin mapeo en enjoy_segment)
  AND NOT EXISTS (
      SELECT 1
      FROM enjoy_segment AS s
      WHERE s.eh_segment = f.eh_segment
        AND s.market_segment_description = 'Complimentary'
  )
GROUP BY f.property, f.stay_date
ORDER BY f.property, f.stay_date;
```

### Query 2 — Reservas en libros por anticipación (el PICKUP)

Exportar como **`pickup_by_lead.csv`**:

```sql
SELECT
    f.property,
    f.stay_date,
    (f.stay_date - f.snapshotdate) AS lead_days,
    SUM(f.rooms) AS rooms_booked
FROM staging.enjoy_fac_hotel AS f
WHERE f.snap_flag = 1
  AND f.property_type not like 'MARINA'
  AND f.rooms IS NOT NULL
  -- misma exclusión que la demanda (v0.6.0): demanda y libros deben medir
  -- la MISMA población, o la conversión libro→real queda sesgada
  AND NOT EXISTS (
      SELECT 1
      FROM enjoy_segment AS s
      WHERE s.eh_segment = f.eh_segment
        AND s.market_segment_description = 'Complimentary'
  )
GROUP BY f.property, f.stay_date, (f.stay_date - f.snapshotdate)
ORDER BY f.property, f.stay_date, lead_days;
```

> **Cadencia histórica de snapshots**: desde 2024 la base captura snapshots
> **diarios**; antes, la capturación era esparcida (~5 snapshots por estancia).
> Ambas eras conviven en el histórico y el motor las maneja por diseño: el
> on-the-books de producción usa el snapshot exacto del corte (as-of), las
> curvas y el panel ML entrenan con la ventana de recencia de 3 años
> (prácticamente toda era diaria), y las features de pickup cuentan DÍAS
> calendario — no snapshots — de modo que "últimos 7 días" significa lo
> mismo en cualquier era.

### Query 3 — Capacidad oficial (el TECHO / ocupación)

Exportar como **`capacity_daily.csv`**:

```sql
SELECT
    property,
    business_date,
    SUM(oficial_inventory) AS available_rooms
FROM public.enjoy_inventory
WHERE property_type not like 'MARINA'
GROUP BY property, business_date
ORDER BY property, business_date;
```

### Fuente 4 (OPCIONAL) — Eventos privados (conciertos, congresos, torneos)

Exportar como **`data/events.csv`** (ruta configurable en `config.yaml` →
`data.events_path`). Es la única fuente que NO viene de la base de
transacciones: son los eventos que el negocio conoce por adelantado
(calendario de eventos de Revenue Management, calendario deportivo/cultural
de la zona). **Mientras no exista el archivo, el motor funciona igual y
declara la fuente ausente en el manifiesto.**

```
event_name,event_date,property
Congreso Tech CR,2026-05-10,CORIN          ← evento SOLO de esa propiedad
Festival Internacional de Música,2026-09-12,  ← blank/NaN = TODO el portafolio
```

Reglas del loader (falla la corrida antes de entrenar si no se cumplen):

| Regla | Detalle |
|---|---|
| Columnas | `event_name` (o `evento`/`nombre`), `event_date` (o `fecha`), `property` opcional (o `propiedad`/`hotel`) |
| Fechas | `YYYY-MM-DD` o `DD/MM/YYYY` (detecta por columna); una fecha ilegible para ambos formatos **detiene la corrida** con el número de filas afectadas |
| Duplicados | (nombre + fecha + propiedad) — **detienen la corrida** con ejemplos |
| `property` | Nombre canónico (mismos nombres que en `demand_daily.csv`); vacío/NaN = evento de portafolio |
| Alcance temporal | Eventos futuros Y pasados: los pasados alimentan las curvas de pickup por ventana de evento (dentro de la ventana de recencia de 3 años) |

Qué hace el motor con cada evento: su fecha entra a la feature de distancia
al "feriado/evento más cercano" de los candidatos ML, y su ventana ±4 días
genera una curva de pickup propia (con fallback si hay poca historia). Un
evento con `property` asignada solo afecta a esa propiedad.

---

## Formato de exportación

| Regla | Detalle |
|---|---|
| Encoding | UTF-8, separador coma, sin BOM |
| Fechas | `YYYY-MM-DD` (ISO) recomendado. El motor también acepta `DD/MM/YYYY` — estándar del negocio — en `capacity_daily`: detecta el formato por columna y elige el que resuelve más fechas, sin configuración. **Importante**: usar UN formato consistente por columna, sin mezclar |
| Nombres de columnas | **EXACTOS** como en cada query (el loader valida) |
| `room_revenue` | El query ya lo convierte a número con punto decimal — **no reformatear después** |
| Sin filas extra | Ni totales, ni encabezados duplicados, ni filas de notas. Las filas completamente vacías (`,,`) se reportan como advertencia `empty_rows` y se ignoran, pero indican un export con ruido — conviene eliminarlas |

**Columnas esperadas por archivo:**

```
demand_daily.csv   → property, stay_date, rooms_sold, room_revenue
pickup_by_lead.csv → property, stay_date, lead_days, rooms_booked
capacity_daily.csv → property, business_date, available_rooms
events.csv (opcional) → event_name, event_date, property (opcional)
```

---

## Dónde colocar los archivos

En la carpeta `data/` de la raíz del proyecto (las rutas por defecto ya están
en `config.yaml` → `data.sources`; solo hay que ajustarlas si los archivos
viven en otro lado):

```yaml
# config.yaml
data:
  sources:
    capacity: data/capacity_daily.csv
    demand:   data/demand_daily.csv
    pickup:   data/pickup_by_lead.csv
```

```
data/
├── demand_daily.csv
├── pickup_by_lead.csv
├── capacity_daily.csv
└── events.csv   ← OPCIONAL: sin este archivo el motor funciona igual
```

> `data/` está en `.gitignore`: los CSV reales nunca se commitean.

---

## Cadencia sugerida

| Agregado | Cadencia | Por qué |
|---|---|---|
| Demanda (Query 1) | Diaria | Cada día se cierra una nueva fecha de estadía |
| Pickup (Query 2) | Diaria | Los libros cambian todos los días (reservas/cancelaciones) |
| Capacidad (Query 3) | Semanal o al cambio | El inventario oficial cambia poco (renovaciones/cierres) |
| Eventos (Fuente 4, opcional) | Al conocerse / al cambio | Un evento nuevo vale más mientras más lead tenga |

> Nota: el pickup **incluye fechas de estadía futuras** — eso es correcto y
> necesario: son las reservas vigentes que alimentan el pronóstico.

---

## Notas importantes

1. **NO unificar nombres de propiedades.** El pipeline canoniza solo las
   variantes (`CORIN`, `Hotel Royal Corin`, `LAPAS`, `SJOSL`, etc.) mediante el
   diccionario en `config.yaml → data.property_aliases`. Si aparece una
   propiedad **nueva**, el pipeline falla ruidosamente a propósito (mejor un error
   visible que un hotel sin capacidad). En ese caso: avisar a analítica para
   agregarla al mapeo.

2. **`snap_flag` es la columna semántica clave**: 0 = realizado, 1 = libros
   futuros. El Query 1 filtra 0 y el Query 2 filtra 1. Si el significado de esa
   columna cambiara en el ETL, avisar — es un cambio de contrato.

3. **`SYSTEM_ADJUST` se excluye de la demanda** (cargos de servicio, siempre
   rooms=0). Si aparecen otros ratecodes de ajuste contable, comunicarlo.

4. **Volumen observado** (referencia): demanda ~14k filas (8 propiedades,
   historial desde 2013); capacidad ~40k filas; pickup ~1.5M filas ya agregado
   — exportar como CSV directo desde pgAdmin/DBeaver, **Excel se queda corto**
   para el pickup.

5. **Los NULL de capacidad se dejan como NULL**: el pipeline aplica un fallback
   documentado (último valor conocido por propiedad) y lo reporta. No rellenar
   con ceros — un cero rompería el techo de ocupación.

6. **El segmento `Complimentary` se excluye de demanda y pickup** (desde
   v0.6.0, 2026-11-17): las habitaciones de cortesía no son demanda operativa.
   La exclusión va en el query con el anti-join `NOT EXISTS` de arriba — no con
   un `LEFT JOIN` con la condición en el `ON` (ese patrón no excluye nada: el
   LEFT JOIN conserva todas las filas de la izquierda) ni con `INNER JOIN`
   (ese tiraría filas cuyo `eh_segment` no existe en `enjoy_segment`).
   Antes de aplicar, verificar el valor EXACTO del segmento — si hay variantes
   de escritura o segmentos hermanos, se excluyen solo los que se confirmen:

   ```sql
   -- spot check: valores de segmento parecidos a complimentary
   SELECT eh_segment, market_segment_description, COUNT(*) AS filas
   FROM enjoy_segment
   WHERE market_segment_description ILIKE '%compl%'
   GROUP BY 1, 2
   ORDER BY 3 DESC;
   ```

   Impacto conocido: al re-exportar la historia completa, la demanda y el
   pickup bajan ligeramente (solo cortesía); las métricas históricas del motor
   se recalculan sobre la nueva población. La demanda y el pickup DEBEN
   re-exportarse JUNTOS — si solo uno cambia, la conversión libro→real queda
   sesgada.

---

## Verificación rápida post-exportación

```text
□ demand_daily.csv   → sin duplicados de (property, stay_date)
□ pickup_by_lead.csv → lead_days >= 0 (negativo = error del loader)
□ capacity_daily.csv → una fila por (property, business_date)
□ Las 8 propiedades aparecen en demanda: LAPAS, VILLAS, SJOSL,
  Hotel Royal Corin, LIRAK, LIREL, MARINA, FIESTA
  (en capacidad pueden venir como CORIN — el alias se aplica solo)
□ pickup_by_lead.csv contiene fechas de estadía FUTURAS (correcto)
□ demand_daily.csv y pickup_by_lead.csv re-exportados JUNTOS con la
  exclusión de Complimentary (v0.6.0) — misma población en ambos
□ events.csv (si existe) → fechas YYYY-MM-DD legibles y sin duplicados
  (nombre + fecha + propiedad)
```

---

## Qué hace analítica con los 3 archivos

Ejecuta el motor sobre los CSV (sin cambios de código). Son **dos modos
distintos y excluyentes** — elegir uno según el objetivo:

```bash
# (A) VERIFICACIÓN: retrocede el corte 90d y pronostica una ventana que YA
# tiene reales, para medir el error real del motor (MAPE/WMAPE). No sirve
# como pronóstico operativo: su ventana termina en el último real.
python -m src.forecasting.run_real

# (B) PRONÓSTICO OPERATIVO: corte = último real y pronostica lo que falta
# (hasta 31-dic o la fecha indicada en --hasta). Éste es el que usa el negocio.
python -m src.forecasting.run_real --futuro
python -m src.forecasting.run_real --futuro --hasta 2027-03-31
```

Salida: `outputs/runs/real-<fecha>/` (modo A) o `outputs/runs/futuro-<fecha>/`
(modo B), cada uno con los 10 entregables + `run_manifest.json`. En el modo B
la ventana aún no tiene reales, así que métricas y banda provienen de un
backtest real previo (etiquetado `metrics_source: injected_backtest` en el
manifiesto) — no se inventan reales futuros.

1. Valida, canoniza propiedades y construye las series diarias
2. Compara 7 candidatos + baseline con protocolo honesto (backtest expanding,
   4 folds trimestrales × el horizonte operativo completo (90d, config
   `benchmark`) sobre la serie agregada, selección de campeón por evidencia
   out-of-sample, desgloses por lead/propiedad/temporada)
3. Pronostica el horizonte configurado del portafolio **y por propiedad**, con:
   - reservas actuales como señal (`current_booked_rn` — reservas en libros al corte del pickup; se usa como piso del forecast y en el backtest)
   - techo de capacidad del inventario y ocupación implícita
   - bandas de incertidumbre conformales con cobertura reportada
   - hotels nuevos (cold-start) estimados desde sus libros, con flag explícito
   - **forecast vs corrida previa**: comparación entre corridas consecutivas publicada en el dataset de Power BI

**Contacto**: equipo de analítica — cualquier duda sobre las queries o el
formato, antes de reintentar a ciegas: el contrato está en este documento y en
`src/forecasting/run_real.py` (`load_real_sources`) + `config.yaml → data`
(fuente de verdad del código).
