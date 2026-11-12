# reporting - delta

## MODIFIED Requirements

### Requirement: Reporte auto-explicado

#### Scenario: Panel de interpretación y validación
- **WHEN** la corrida tiene métricas
- **THEN** la precisión se juzga por horizonte — corto (≤6d), medio (7-29d), medio-largo (30-59d) y **rabillo (60d+, que agruupa 60-89 y 90+)** — contra bandas de la INDUSTRIA configurables (perfil resort/estacional por defecto), con pooling ponderado por volumen entre las bandas de lead del grupo
- **THEN** el rabillo tiene fila propia: agrupado con 30-59 bajo un único "largo (30d+)" salía "En banda" mientras el horizonte que el negocio pregunta (">60 días") quedaba diluido (medido en `real-20261111-0842`: 60-89 12.4% y 30-59 11.1% en el mismo grupo, con 90+ en 20.3%)
- **THEN** la fila de convergencia del error declara su lente (backtest T-90..T-1, as-of) para que no se lea como contradicción con las filas de banda industria, que usan la ventana de verificación

#### Scenario: Banda de exactitud por horizonte en la documentación técnica
- **WHEN** la corrida genera `technical_documentation.md`
- **THEN** el documento publica la tabla de umbrales por horizonte (en banda / ajustar desde / deteriorado desde) con su fuente, y la regla de consumo: a ≤ 30 días el punto (P50) es comprometible a nivel diario; a > 60 días el punto es dirección y se consume la banda P10-P90 con granularidad semanal/mensual
- **THEN** sin `benchmark_bands` configuradas la sección se omite (la corrida no falla)
