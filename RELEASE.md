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

## Platform Release Checklist (`v0.2.0` overall baseline)

> `v0.2.0` tracks the overall platform release checklist below; `utility-evaluation-v3` is a feature release tag built on top of that baseline.

- [x] Argon2 + JWT + `HttpOnly` cookie authentication and 4-role RBAC
- [x] Cross-tenant isolation across projects, datasets, runs, jobs, and Copilot
- [x] Differential Privacy audit (`delta < 1/N`, bounds/vocab checks, server-only metadata)
- [x] Copilot prompt-injection, secret-isolation, and output-sanitization tests
- [x] PostgreSQL `503` handler, Celery worker-lost recovery, MLflow/Ollama/Prometheus outage tolerance
- [x] Docker Compose restart and persistent volume verification
- [x] Performance & memory benchmark suite (`backend/tests/performance/`)
- [x] No `.env` or production secrets committed

---

## Feature Release: Utility Evaluation v3 (`utility-evaluation-v3`)

### Summary
Adds optional repeated holdout TSTR/TRTR evaluation (`n_splits` `1–30`, explicit `seeds`, paired differences, win/near-parity rates, partial-failure tracking, and heuristic stability labels) alongside the preserved v2 single-split evaluator, with zero database migrations.

### Files in Tag `utility-evaluation-v3` (`02b3f63`)
- **Newly added v3 files**:
  - `ml_engine/src/synthforge_engine/utility/repeated.py`
  - `ml_engine/tests/test_utility_repeated.py`
- **Modified for v3 integration**:
  - `ml_engine/src/synthforge_engine/utility/__init__.py`
  - `backend/app/schemas/utility.py`, `backend/app/services/utility_service.py`, `backend/tests/test_utility_api.py`
  - `frontend/src/lib/types.ts`, `frontend/src/lib/api.ts`, `frontend/src/app/synthesis/page.tsx`, `frontend/src/app/utility/[id]/page.tsx`
- **Modified in v2 reliability / Copilot / light-UI work included in commit `02b3f63`** (preserved intact by v3):
  - `ml_engine/src/synthforge_engine/utility/evaluator.py`, `metrics.py`, `preprocessing.py`, `ml_engine/tests/test_utility.py` (v2 single-split behavior preserved untouched by v3)
  - `backend/app/api/v1/copilot.py`, `backend/app/services/copilot/graph.py`
  - `frontend/src/app/globals.css`, `layout.tsx`, `dashboard/page.tsx`, `datasets/page.tsx`, `datasets/[id]/page.tsx`, `src/lib/utils.ts`, and `src/components/layout/` (`dashboard-layout.tsx`, `header.tsx`, `sidebar.tsx`)

### Verified Test & Build Results
- **ML Engine (`pytest -q`)**: `106 passed` (`39` v2 utility tests + `15` v3 repeated utility tests + remaining engine tests)
- **Backend (`pytest -q`)**: `85 passed`
- **Frontend**: `npx tsc --noEmit` passed; `npm run build` passed (`20/20` routes generated)

### Captured UI Reports
- [Utility v3 Classification Report (`purchased`, 3 splits)](docs/screenshots/utility-v3-classification.png)
- [Utility v3 Regression Report (`income`, 3 splits)](docs/screenshots/utility-v3-regression.png)

### Known Limitations & Technical Debt
- **Correlated splits**: Repeated holdout splits overlap and are not statistically independent; variance reflects sensitivity to real train/test partitioning for a fixed synthetic dataset rather than synthetic-generator seed variability.
- **Heuristic stability thresholds**: `stable` (`<= 5.0`), `moderate_variance` (`<= 15.0`), and `unstable` (`> 15.0`) on `utility_score` sample `std` are project-defined heuristics.
- **Pre-existing ESLint errors**: Two `react-hooks/set-state-in-effect` errors on lines 45 and 51 of `frontend/src/app/synthesis/page.tsx` predate Utility Evaluation v3 (present at commit `a73ae86`) and remain un-suppressed.
