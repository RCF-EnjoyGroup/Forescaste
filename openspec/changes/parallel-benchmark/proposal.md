# Proposal - parallel-benchmark

## Contexto

Tras `speed-up-feature-building` la corrida de verificación tarda ~7.5 min y
dos tercios son los benchmarks de folds (`real_fold_metrics`: RN, segmentos,
revenue, ADR y, en `--futuro`, el benchmark as-of de la evaluación). Corren en
un solo núcleo; cada (fold, propiedad, candidato) es independiente.

## Decisión

`real_fold_metrics` arma una tarea por (fold, propiedad, candidato) y las
corre con `joblib` (backend loky) cuando `benchmark.n_jobs` ≠ 1. Los
resultados se ensamblan en el orden serial, así que métricas, panel de
errores y predicciones no dependen de `n_jobs`. Default en `config.yaml`:
8 procesos (rinde igual que todos los núcleos con menos memoria).
`n_jobs: 1` restaura la ejecución en serie.

## Verificación

- Benchmark RN real: 74 s (serie) → 25 s con 8 procesos; idéntico
  (`check_exact=True`) con 8, 16 y todos los núcleos.
- Corridas completas real y `--futuro`, serie vs paralelo: ver tasks.
- Test `tests/test_parallel_benchmark.py`.
