# System Baseline

Measured on the local development host prior to running benchmarks.

## Hardware & Runtime Versions

- **Physical RAM**: `15.23 GB`
- **Python**: `3.13.12`
- **Key Packages**:
  - `fastapi==0.165.0`
  - `SQLAlchemy==2.1.9`
  - `celery==5.7.0`
  - `mlflow==3.18.0`
  - `torch==2.15.0`
  - `opacus==1.6.0`

## Docker Container Baseline (`docker stats --no-stream`)

| Container | CPU % | Memory Usage | Memory % |
| --- | --- | --- | --- |
| `synthforge-mlflow` | `2.80%` | `2.462 GiB / 7.375 GiB` | `33.39%` |
| `synthforge-grafana` | `0.45%` | `77.47 MiB / 7.375 GiB` | `1.03%` |
| `synthforge-postgres` | `0.00%` | `37.64 MiB / 7.375 GiB` | `0.50%` |
| `synthforge-prometheus` | `0.16%` | `23.78 MiB / 7.375 GiB` | `0.31%` |
| `synthforge-redis` | `0.76%` | `9.074 MiB / 7.375 GiB` | `0.12%` |

## Observations

- `synthforge-mlflow` accounts for the largest container memory footprint (`2.462 GiB`, `326` PIDs) inside the WSL2 Docker allocation (`7.375 GiB`).
- PostgreSQL, Redis, Prometheus, and Grafana combined use under `150 MiB` at idle.
