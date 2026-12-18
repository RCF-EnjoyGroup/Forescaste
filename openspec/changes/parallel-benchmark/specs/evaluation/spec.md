# evaluation - delta

## ADDED Requirements

### Requirement: Benchmark de folds en paralelo sin cambio de resultados
El sistema SHALL poder evaluar los candidatos de cada (fold, propiedad) en procesos paralelos según `benchmark.n_jobs`, y SHALL producir métricas de folds, panel de errores y predicciones idénticos a la ejecución en serie.

#### Scenario: Ejecución en paralelo
- **WHEN** `benchmark.n_jobs` es distinto de 1
- **THEN** las tareas (fold, propiedad, candidato) corren en procesos y sus resultados se ensamblan en el orden serial

#### Scenario: Ejecución en serie
- **WHEN** `benchmark.n_jobs` es 1
- **THEN** el benchmark corre en el proceso principal, como antes
