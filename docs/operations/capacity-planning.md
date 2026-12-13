# SYNTHFORGE Capacity Planning & Resource Allocation (Phase 4.5-D)

## 1. Container Resource Limits & Shutdown Grace Periods

| Service | CPU Limit | Memory Limit | Memory Reservation | Concurrency / Pool | `stop_grace_period` |
|---|---|---|---|---|---|
| `nginx` | 0.50 | 256 MiB | 64 MiB | `worker_processes auto` | 15s |
| `frontend` | 1.00 | 512 MiB | 128 MiB | Node standalone | 15s |
| `api` | 2.00 | 2048 MiB | 512 MiB | 2 Uvicorn workers | 30s |
| `postgres` | 1.00 | 1536 MiB | 512 MiB | `max_connections=150` | 30s |
| `redis` | 0.50 | 512 MiB | 128 MiB | AOF persistence | 15s |
| `mlflow` | 1.00 | 1024 MiB | 256 MiB | Gunicorn/FastAPI | 30s |
| `worker-cpu` | 2.00 | 2048 MiB | 512 MiB | `CELERY_CPU_CONCURRENCY=2` | 120s |
| `worker-isolated` | 2.00 | 4096 MiB | 1024 MiB | `CELERY_ISOLATED_CONCURRENCY=1` (`solo`, CPU DP-VAE) | 180s |
| `worker-eval` | 2.00 | 2048 MiB | 512 MiB | `CELERY_EVAL_CONCURRENCY=2` | 120s |
| `worker-maintenance` | 0.50 | 512 MiB | 128 MiB | `concurrency=1` (`solo`) | 30s |
| `celery-beat` | 0.50 | 256 MiB | 64 MiB | Single scheduler | 15s |
| `backup` | 0.50 | 512 MiB | 128 MiB | Single locked job | 60s |
| `prometheus` | 0.50 | 512 MiB | 128 MiB | 15s scrape | 15s |
| `grafana` | 0.50 | 512 MiB | 128 MiB | Single instance | 15s |

**Total Memory Envelope:** ~14.75 GiB hard limit ceiling (~3.7 GiB reserved), fitting a 16 GB host when workloads are not simultaneously peaking, or 32 GB+ recommended for sustained concurrent CTGAN/TVAE + DP-VAE runs.

## 2. Database Connection Budget

With defaults `DB_POOL_SIZE=4` and `DB_MAX_OVERFLOW=4` (max **8 connections per Python process**):

- `api` (2 Uvicorn workers): `2 × 8 = 16`
- `worker-cpu` (1 parent + 2 prefork children = 3 processes): `3 × 8 = 24`
- `worker-isolated` (`solo`, 1 process): `1 × 8 = 8`
- `worker-eval` (1 parent + 2 prefork children = 3 processes): `3 × 8 = 24`
- `worker-maintenance` (`solo`, 1 process): `1 × 8 = 8`
- `celery-beat` (1 process): `1 × 8 = 8` (idle; does not open app DB sessions)
- `mlflow` + `backup`/`migrate`/admin: `~15`
- **Maximum theoretical total:** `~103` connections vs. PostgreSQL `max_connections=150` (**~31% safety margin**).

## 3. Graceful Shutdown & Grace-Period Expiration

- **API (`30s`):** FastAPI `lifespan` finishes active requests within 30s and calls `engine.dispose()`.
- **Celery Workers (`120s` / `180s`):** Workers stop consuming new tasks on `SIGTERM` (`worker_shutting_down`), allow in-flight tasks up to `stop_grace_period` to finish and commit, and dispose SQLAlchemy pools on `worker_shutdown`.
- **If `stop_grace_period` expires:** Because `task_acks_late=True` and `task_reject_on_worker_lost=True` are enabled, unacknowledged tasks are redelivered or reconciled by `worker-maintenance`. For DP-VAE, PostgreSQL advisory locks + reservation accounting prevent duplicate execution or premature budget release when an artifact may already exist.

## 4. Storage & Bottleneck Guidance

- **Storage:** Monitor `synthforge_storage_free_bytes{volume="app_storage"}` and `volume="backup_storage"`. Low-disk warnings trigger below `STORAGE_LOW_DISK_THRESHOLD_BYTES` (default 1 GiB) without deleting user datasets or artifacts.
- **Bottlenecks:** DP-VAE runs on CPU (`isolated_training`, concurrency 1); CTGAN/TVAE are memory-intensive on wide datasets (mitigated by Phase 3.2's 25M-cell and 500-column limits).
