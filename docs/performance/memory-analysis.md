# Memory Analysis

Measured via Python `tracemalloc` (`pytest tests/performance/test_memory_usage.py`) for end-to-end Gaussian Copula synthesis + statistical fidelity evaluation.

## Peak Python Heap Allocation (`tracemalloc`)

| Dataset Size | Workload | Peak Traced Memory |
| --- | --- | --- |
| `1,000` rows | Gaussian Copula synthesis + Fidelity evaluation | `1.07 MB` |
| `10,000` rows | Gaussian Copula synthesis + Fidelity evaluation | `3.75 MB` |

## Recommendations for 16 GB Hosts

1. Keep Celery worker concurrency at `1` (`--pool=solo` or `-c 1`) when running CTGAN, TVAE, or DP-VAE training jobs concurrently to prevent PyTorch memory spikes.
2. Monitor `synthforge-mlflow` (`2.462 GiB` observed in `docker stats`) and `vmmemWSL` (`3.53 GB` observed in `Get-Process`) when running Docker alongside local Ollama (`qwen3.5:4b`).
