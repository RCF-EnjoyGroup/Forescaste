# feature-engineering - delta

## ADDED Requirements

### Requirement: Construcción de features sin recálculo redundante
El sistema SHALL calcular una sola vez por estancia las features de serie y calendario del panel de entrenamiento ML, y SHALL memoizar las consultas por fecha del calendario de feriados, sin cambiar ningún valor de feature ni resultado del modelo.

#### Scenario: Panel con varios leads por estancia
- **WHEN** el panel de entrenamiento trae varias filas (leads) para la misma estancia
- **THEN** las features de serie y calendario se calculan una vez y cada fila agrega solo su on-the-books y su lead

#### Scenario: Resultados idénticos
- **WHEN** se corre el benchmark con y sin la optimización
- **THEN** métricas de folds, panel de errores y predicciones son idénticos bit a bit
