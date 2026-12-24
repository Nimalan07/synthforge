# SYNTHFORGE

**Multi-Tenant Synthetic Tabular Data Generation, Privacy Evaluation, MLOps & Local AI Copilot Platform**

SYNTHFORGE generates synthetic tabular datasets using statistical and deep-learning models, evaluates them across statistical fidelity, downstream ML utility (TSTR vs. TRTR), and empirical privacy attacks, tracks experiments in MLflow, runs 4-queue async jobs with Celery + Redis, monitors infrastructure with Prometheus + Grafana, protects data with encrypted local backups, and explains results through a grounded LangGraph + Ollama AI Copilot.

---

## Architecture Overview

```mermaid
flowchart LR
  Internet["Browser / Client"] -->|HTTPS 443 TLS 1.2/1.3| Nginx["Nginx Reverse Proxy (:80/:443)"]
  Nginx -->|/| Web["Next.js 16 (:3000)"]
  Nginx -->|/api/| API["FastAPI (:8000)"]
  API --> Auth["JWT + jti Revocation + CSRF + RBAC"]
  API --> PG[("PostgreSQL 17 (synthforge_db + mlflow_db)")]
  API --> Storage[("LocalStorage (2750/0640, GID 10005)")]
  API -->|Enqueue job_id| Redis[("Redis 7 (Auth + AOF)")]
  Redis --> Workers["4 Celery Queues (cpu, isolated, eval, maintenance) + Beat"]
  Workers --> Engine["synthforge_engine (Copula, CTGAN, TVAE, DP-VAE, Eval)"]
  Workers --> PG
  Workers --> Storage
  API & Workers -->|Basic Auth| MLflow["MLflow 3.18 (:5000)"]
  MLflow --> PG
  API -->|LangGraph| Ollama["Local Ollama (qwen3.5:4b :11434)"]
  Prom["Prometheus (:9090)"] -->|Bearer /metrics| API
  Prom -->|Scrape :9101-9104| Workers
  Grafana["Grafana (:3001)"] -->|Queries| Prom
  Backup["Backup Container (UID 10002, :ro storage)"] -->|AES-256-GCM SFBK01| BackupVol[("Local backup_data")]
  Backup --> PG
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full ERD, security boundaries, and production network isolation details.

---

## Core Features

- **Synthesis Engines**: Gaussian Copula, CTGAN, TVAE, and experimental DP-VAE (Opacus `1.6.0` DP-SGD with cumulative RDP privacy-budget accounting).
- **3-Dimensional Evaluation**:
  - **Statistical Fidelity**: KS, Wasserstein, TVD, category coverage, correlation, and missingness similarity.
  - **Downstream ML Utility (v2 + v3)**: TSTR (Train on Synthetic, Test on Real) vs. TRTR for classification (`accuracy`, `precision`, `recall`, weighted `f1`, `macro_f1`, `per_class_f1`, `roc_auc`) and regression (`mae`, `rmse`, `r2`), with optional repeated holdout evaluation (`1–30` splits), paired differences, win/near-parity rates, and sample-size reliability warnings.
  - **Empirical Privacy Risk**: Membership Inference Attack (MIA), Nearest-Neighbor DCR, and Attribute Inference.
- **Trade-off Lab**: Multi-run comparison and Pareto frontier analysis on immutable dataset versions.
- **4-Queue Async MLOps & Monitoring**: MLflow (`:5000`, PostgreSQL-backed with Basic Auth), Celery + Redis persistent background jobs (`cpu_synthesis`, `isolated_training`, `evaluation`, `maintenance` + Beat), Prometheus (`:9090`), and Grafana (`:3001`).
- **AI Copilot**: LangGraph + local Ollama (`qwen3.5:4b`) with Fidelity, Privacy, Utility, and Recommendation agents grounded in PostgreSQL experiment metadata (no SQL/filesystem tool execution).
- **Security & Backup Hardening**: Argon2 password hashing (`pwdlib`), JWT (`HttpOnly` cookies + `jti` revocation), Redis-backed rate limiting, CSRF, Next.js nonce CSP, 4-role RBAC + tenant isolation, shared-group (`2750`/`0640`) atomic storage, and `AES-256-GCM` encrypted local backups (`7d/4w/6m` retention) with pre-migration verification and transactional `pg_restore`.

---

## Local Installation

### Prerequisites
- Python `3.13.12` (tested)
- Node.js 20+ & npm
- Docker Desktop
- Ollama with `qwen3.5:4b` pulled (`ollama pull qwen3.5:4b`)

### 1. Environment & Docker Infrastructure

```powershell
cd C:\Users\HP\synthforge
Copy-Item .env.example .env
docker compose up -d
```

| Service | Image | Port | Persistent Volume |
| --- | --- | --- | --- |
| `postgres` | `postgres:17-alpine` | `5433:5432` | `synthforge_postgres_data` |
| `redis` | `redis:7-alpine` | `6379:6379` | `synthforge_redis_data` |
| `mlflow` | `ghcr.io/mlflow/mlflow:v3.18.0` | `5000:5000` | `synthforge_mlflow_data` |
| `prometheus` | `prom/prometheus:v3.2.1` | `9090:9090` | `synthforge_prometheus_data` |
| `grafana` | `grafana/grafana:11.6.0` | `3001:3000` | `synthforge_grafana_data` |

> Never run `docker compose down -v` against an environment with data you want to keep; `-v` deletes named volumes.

### 2. Backend & ML Engine

```powershell
cd C:\Users\HP\synthforge\backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e ..\ml_engine
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 3. Celery Worker

```powershell
cd C:\Users\HP\synthforge\backend
.\venv\Scripts\celery.exe -A app.workers.celery_app:celery_app worker --loglevel=INFO --pool=solo -Q cpu_synthesis,isolated_training,evaluation,maintenance
```

### 4. Frontend

```powershell
cd C:\Users\HP\synthforge\frontend
npm install
npm run dev
```

URLs: Frontend `http://localhost:3000` · Swagger `http://127.0.0.1:8000/docs` · MLflow `http://localhost:5000` · Prometheus `http://localhost:9090` · Grafana `http://localhost:3001`

---

## Environment Variables

See [.env.example](.env.example) for development and [.env.production.example](.env.production.example) + `docker-compose.prod.yml` (requires Docker Compose `v2.20.3+` for `!override`) for production. Key production settings:

- `APP_ENV=production`: enables `Secure=True` on `HttpOnly` auth cookies (requires HTTPS).
- `JWT_SECRET_KEY`: replace the dev default with a 32+ byte random secret in production.
- `POSTGRES_PASSWORD` & `GRAFANA_ADMIN_PASSWORD`: override dev defaults before any shared/production deployment.

---

## Troubleshooting

- **Celery worker ignores jobs**: Ensure `-Q cpu_synthesis,isolated_training,evaluation,maintenance` and `--pool=solo` (on Windows) are passed.
- **`401 Unauthorized` in browser**: Sign in at `/login` (sets `HttpOnly` `synthforge_access_token` cookie). If `APP_ENV=production` on plain HTTP `localhost`, cookies with `Secure=True` will not be sent.
- **Copilot returns `503` / `504`**: Verify Ollama is running (`Invoke-RestMethod http://localhost:11434/api/tags`) and `qwen3.5:4b` is available.

---

## Known Limitations

- **DP-VAE is experimental**: Runs with `secure_mode=False` (`dp_status="experimental"`) unless `torchcsprng` is installed and enabled. `detect_schema(df)` inspects input column types prior to DP-SGD.
- **Local storage & backups**: `STORAGE_BACKEND=local` persists artifacts on local disk (`2750`/`0640`, `GID 10005`), and encrypted backups (`SFBK01` AES-256-GCM) are local-only; offsite cloud replication is intentionally excluded from deployment scope.
- **Container Base OS CVEs**: Trivy scans show `0 CRITICAL` and `0` Python-package vulnerabilities, with `11` distinct unfixed upstream Debian 13 `HIGH` OS CVEs (`47` findings) documented and mitigated via non-root execution, internal network isolation, and PostgreSQL (no SQLite).
- **Single-process Windows Celery**: `--pool=solo` executes one task at a time per worker on Windows.

---

## Utility Evaluation v3 (Repeated Holdout)

Utility Evaluation v3 adds optional repeated holdout evaluation on top of the preserved v2 single-split evaluator:

- **v2 compatibility (`n_splits=1`, default):** Existing requests without `n_splits` (or `n_splits=1` with `seeds=None`) execute the unchanged v2 single-split path. No database migrations were required.
- **Repeated splits (`n_splits=1..30` with optional `seeds`):** Validates that `seeds`, when supplied, is non-empty, contains no duplicates, and matches `len(seeds) == n_splits`. Evaluates TRTR and TSTR on the same held-out real test split per seed, aggregates descriptive statistics (`mean`, sample `std` with `ddof=1`, `min`, `max`, `iqr`), tracks failed splits in `failed_splits` without converting them to zero scores, and reports `win_rate` (`TSTR >= TRTR`) and `near_parity_rate` (`ratio >= 0.9`).
- **Direction-consistent paired differences:** Uses `TSTR macro_f1 - TRTR macro_f1` for classification and `TRTR MAE - TSTR MAE` (plus separate `TSTR R² - TRTR R²`) for regression, so positive differences always indicate TSTR outperformed TRTR.

### API Examples (`POST /api/v1/synthesis-runs/{synthesis_run_id}/evaluate-utility`)

**Classification (3 explicit seeds):**
```json
{
  "target_column": "purchased",
  "task_type": "classification",
  "model_family": "random_forest",
  "n_splits": 3,
  "seeds": [42, 43, 44]
}
```

**Regression (3 splits, MAE-based ratio + separate R² difference):**
```json
{
  "target_column": "income",
  "task_type": "regression",
  "model_family": "linear",
  "n_splits": 3,
  "seeds": [7, 8, 9]
}
```

**Abbreviated repeated classification response (captured demo run, `results.repeated_evaluation`):**
```json
{
  "utility_score": 82.68,
  "tstr_to_trtr_ratio": 0.8268,
  "results": {
    "primary_metric": "macro_f1",
    "evaluation_confidence": "very_limited_exploratory",
    "repeated_evaluation": {
      "n_splits_requested": 3,
      "n_splits_succeeded": 3,
      "n_splits_failed": 0,
      "stability_label": "moderate_variance",
      "win_rate": 0.0,
      "near_parity_rate": 0.0,
      "utility_score_stats": { "mean": 82.68, "std": 9.51, "min": 71.88, "max": 89.81, "iqr": 8.97 },
      "paired_diff_stats": { "metric": "macro_f1", "mean": -0.1716, "std": 0.0970 },
      "statistical_limitations": [
        "Repeated holdout splits share overlapping training and test observations and are therefore correlated rather than independent samples.",
        "Repeated splits over a single fixed synthetic dataset measure sensitivity to real-data partitioning, not variability across synthetic generation seeds."
      ]
    }
  }
}
```

> **Regression ratio vs. capped score:** The regression utility ratio (`TRTR MAE / TSTR MAE`) may exceed `100%` when TSTR MAE is lower than TRTR MAE (for example, `100/100` utility score, `101.7%` TSTR/TRTR ratio, `0` std, `stable`, `100%` win rate, and `100%` near-parity rate in the captured regression demo run). The displayed `utility_score` is capped at `100`, so a ratio above `100%` does not imply a score above the maximum.

> **Methodology & Limitations:** Repeated holdout splits share overlapping observations and are **not statistically independent**. They measure sensitivity to real train/test partitioning for a fixed synthetic dataset, not synthetic-generator seed variability. Stability labels (`stable <= 5.0`, `moderate_variance <= 15.0`, `unstable > 15.0` on `utility_score` sample `std`) are project-defined heuristics, not universal statistical standards.

### Captured UI Reports

- [Utility v3 Classification Report (`purchased`, 3 splits)](docs/screenshots/utility-v3-classification.png)
- [Utility v3 Regression Report (`income`, 3 splits)](docs/screenshots/utility-v3-regression.png)

### Latest Verified Test & Build Counts

- **ML Engine (`ml_engine/tests`):** `115 passed` (`91.03s`, includes `54` v2/v3 utility tests and `7` DP-VAE tests).
- **Backend (`backend/tests`):** `167 passed, 1 skipped` (`343.49s` against disposable PostgreSQL 17 + Redis 7; `1` skipped on Windows due to symlink privilege in `test_local_storage.py`, which passed `7/7` inside Linux container `synthforge-backend:g1-test`; the `1` diagnostic `MLFLOW_HTTP_REQUEST_TIMEOUT=1` timeout in `test_batch_43c_mlflow_auth.py` passed `3/3` in `54.24s` with default timeout).
- **Frontend (`frontend`):** `npm run lint` (`0` errors, `0` warnings), `npx tsc --noEmit` (`0` errors), `npm run build` (`20/20` routes).
- **Staging E2E (14 healthy containers behind Nginx HTTPS):** 2,000-row upload/profile/preprocess, async `gaussian_copula` synthesis (`6.11s`), fidelity (`4.07s`), Utility v3 (`6.10s`), privacy (`2.05s`), and isolated DP-VAE (`26.37s`) completed in `57s` with `0` container restarts and `0` OOMKills.

---

## Additional Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — System diagrams, ERD, ML pipeline, AI Copilot, RBAC, tenant isolation, and privacy boundaries.
- [RELEASE.md](RELEASE.md) — Test commands, dated benchmark snapshots, and release checklist.
