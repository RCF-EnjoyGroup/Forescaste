## ADDED Requirements

### Requirement: Publicación condicionada de revenue
El sistema SHALL poblar las columnas de revenue, ADR y RevPAR del dataset y los KPIs ejecutivos solo cuando la puerta de publicación esté superada; en caso contrario los campos SHALL ser `null` y el reporte SHALL explicar el motivo sin romper la corrida.

#### Scenario: Dataset con revenue publicado
- **WHEN** la corrida supera la puerta de ADR y revenue
- **THEN** `final_forecast_revenue`, `adr_forecast` y la banda de revenue están poblados en la tabla y en Power BI
- **THEN** el área de modelo declara el campeón de ADR además del de RN

#### Scenario: Dataset en sombra
- **WHEN** la corrida no supera la puerta
- **THEN** las columnas existen pero son `null`, con el motivo en el manifiesto
- **THEN** la sección HTML de revenue se omite con un mensaje y la corrida no falla

#### Scenario: Mix por segmento de revenue
- **WHEN** se publica revenue por segmento
- **THEN** el dataset expone la participación de cada segmento en el revenue y su suma reconcilia con el total de la propiedad