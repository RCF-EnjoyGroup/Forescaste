# Tasks - parallel-benchmark

- [x] Tareas (fold, propiedad, candidato) en `real_fold_metrics` con `joblib`
- [x] `benchmark.n_jobs` en config (default 8) y en las 5 llamadas de `run_real`
- [x] Test serie vs paralelo (`tests/test_parallel_benchmark.py`)
- [x] Benchmark RN real: 74 s → 25 s, idéntico con 8/16/todos los núcleos
- [x] Corrida real completa serie vs paralelo: entregables idénticos; 441 s → 273 s
- [x] Corrida `--futuro` completa serie vs paralelo: entregables idénticos; 565 s → 313 s
