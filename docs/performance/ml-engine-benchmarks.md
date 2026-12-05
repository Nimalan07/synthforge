# ML Engine Benchmarks

Measured via `pytest tests/performance/test_ml_engine_performance.py` on a 4-column mixed tabular dataset (`age`, `income`, `segment`, `approved`).

## Synthesis & Evaluation Timings

| Workload | Rows | Parameters | Elapsed Time |
| --- | --- | --- | --- |
| Gaussian Copula | `1,000` | default | `0.114 s` |
| Fidelity Evaluation | `1,000` | default | `0.080 s` |
| Utility Evaluation (TSTR/TRTR) | `1,000` | `random_forest` | `0.486 s` |
| Gaussian Copula | `10,000` | default | `0.105 s` |
| Fidelity Evaluation | `10,000` | default | `0.103 s` |
| Utility Evaluation (TSTR/TRTR) | `10,000` | `random_forest` | `1.862 s` |
| CTGAN | `1,000` | `epochs=2` | `13.748 s` |
| TVAE | `1,000` | `epochs=2` | `10.960 s` |

## Notes

- Statistical synthesis (`gaussian_copula`) and fidelity evaluation complete in ~`0.1 s` up to `10,000` rows.
- Deep-learning generators (`ctgan`, `tvae`) are significantly more compute-intensive even at `epochs=2` (`10.96 s–13.75 s`), reinforcing the necessity of asynchronous Celery execution (`synthesis` queue) and `--pool=solo` / sequential deep-learning execution on 16 GB RAM hosts.
