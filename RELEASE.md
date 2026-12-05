# SYNTHFORGE Release & Benchmarks

## Reproducible Verification Commands

```powershell
# Backend full test suite (unit, security, resilience, performance)
cd C:\Users\HP\synthforge\backend
.\venv\Scripts\pytest.exe -v

# Frontend production build
cd C:\Users\HP\synthforge\frontend
npm run build

# Database migration state
cd C:\Users\HP\synthforge\backend
.\venv\Scripts\alembic.exe current
.\venv\Scripts\alembic.exe heads

# Infrastructure & Git hygiene
cd C:\Users\HP\synthforge
docker compose ps
git diff --check
```

---

## Dated Benchmark Snapshot (`2026-12-05`)

**Environment**: `15.23 GB` physical RAM · Windows · Python `3.13.12` · FastAPI `0.165.0` · SQLAlchemy `2.1.9` · Celery `5.7.0` · Torch `2.15.0` · Opacus `1.6.0`.

> These measurements are snapshots from the local development environment and tested workloads, not production capacity guarantees. `tracemalloc` tracks Python heap allocations only, not native PyTorch/NumPy RSS.

### API & Job Submission (`test_api_performance.py`, `test_job_throughput.py`)

| Workload | Avg Latency | P50 | P95 | Throughput | Errors |
| --- | --- | --- | --- | --- | --- |
| 100 Sequential (`/api/v1/health`) | `14.39 ms` | `13.22 ms` | `20.79 ms` | `69.5 req/s` | `0` |
| 10 Concurrent (`/api/v1/health/database`) | `184.48 ms` | `185.08 ms` | `221.51 ms` | `42.4 req/s` | `0` |
| 25 Concurrent (`/api/v1/health/database`) | `253.73 ms` | `261.82 ms` | `306.22 ms` | `73.6 req/s` | `0` |
| 50 Concurrent (`/api/v1/health/database`) | `355.79 ms` | `372.75 ms` | `431.56 ms` | `84.5 req/s` | `0` |
| Job Submission (`batch=5 / 10 / 20`) | — | — | — | `11.0 / 18.8 / 18.4 jobs/s` | `0` |

### ML Engine & Memory (`test_ml_engine_performance.py`, `test_memory_usage.py`)

| Workload | Rows | Elapsed / Peak `tracemalloc` |
| --- | --- | --- |
| Gaussian Copula | `1,000` / `10,000` | `0.114 s` / `0.105 s` |
| Statistical Fidelity | `1,000` / `10,000` | `0.080 s` / `0.103 s` |
| Utility (TSTR/TRTR) | `1,000` / `10,000` | `0.486 s` / `1.862 s` |
| CTGAN (`epochs=2`) | `1,000` | `13.748 s` |
| TVAE (`epochs=2`) | `1,000` | `10.960 s` |
| Synthesis + Fidelity Peak Heap | `1,000` / `10,000` | `1.07 MB` / `3.75 MB` |

---

## Release Checklist (`v0.2.0`)

- [x] Argon2 + JWT + `HttpOnly` cookie authentication and 4-role RBAC
- [x] Cross-tenant isolation across projects, datasets, runs, jobs, and Copilot
- [x] Differential Privacy audit (`delta < 1/N`, bounds/vocab checks, server-only metadata)
- [x] Copilot prompt-injection, secret-isolation, and output-sanitization tests
- [x] PostgreSQL `503` handler, Celery worker-lost recovery, MLflow/Ollama/Prometheus outage tolerance
- [x] Docker Compose restart and persistent volume verification
- [x] Performance & memory benchmark suite (`backend/tests/performance/`)
- [x] No `.env` or production secrets committed
