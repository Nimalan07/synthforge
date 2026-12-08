# SYNTHFORGE

**Synthetic Tabular Data Generation, Privacy Evaluation, MLOps & Local AI Copilot Platform**

SYNTHFORGE generates synthetic tabular datasets using statistical and deep-learning models, evaluates them across statistical fidelity, downstream ML utility (TSTR vs TRTR), and empirical privacy attacks, tracks experiments in MLflow, runs async jobs with Celery + Redis, monitors infrastructure with Prometheus + Grafana, and explains results through a grounded LangGraph + Ollama AI Copilot.

---

## Core Features

- **Synthesis Engines**: Gaussian Copula, CTGAN, TVAE, and experimental DP-VAE (Opacus `1.6.0` DP-SGD).
- **3-Dimensional Evaluation**:
  - **Statistical Fidelity**: KS, Wasserstein, TVD, category coverage, correlation, and missingness similarity.
  - **Downstream ML Utility (v2 + v3)**: TSTR (Train on Synthetic, Test on Real) vs TRTR for classification (`accuracy`, `precision`, `recall`, weighted `f1`, `macro_f1`, `per_class_f1`, `roc_auc`) and regression (`mae`, `rmse`, `r2`), with optional repeated holdout evaluation (`1–30` splits), paired differences, win/near-parity rates, and sample-size reliability warnings.
  - **Empirical Privacy Risk**: Membership Inference Attack (MIA), Nearest-Neighbor DCR, and Attribute Inference.
- **Trade-off Lab**: Multi-run comparison and Pareto frontier analysis on immutable dataset versions.
- **MLOps & Monitoring**: MLflow (`:5000`), Celery + Redis persistent background jobs (`BackgroundJob` in PostgreSQL), Prometheus (`:9090`), and Grafana 8-panel dashboard (`:3001`).
- **AI Copilot**: LangGraph + local Ollama (`qwen3.5:4b`) with Fidelity, Privacy, Utility, and Recommendation agents grounded in PostgreSQL experiment metadata.
- **Security**: Argon2 password hashing (`pwdlib`), JWT + `HttpOnly` cookie sessions (`PyJWT`), 4-role RBAC (`owner`, `admin`, `member`, `viewer`), and strict organization-scoped tenant isolation.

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
.\venv\Scripts\celery.exe -A app.workers.celery_app:celery_app worker --loglevel=INFO --pool=solo -Q celery,synthesis,evaluation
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

See [.env.example](.env.example) for the full reference. Key differences between development and production:

- `APP_ENV=production`: enables `Secure=True` on `HttpOnly` auth cookies (requires HTTPS).
- `JWT_SECRET_KEY`: replace the dev default with a 32+ byte random secret in production.
- `POSTGRES_PASSWORD` & `GRAFANA_ADMIN_PASSWORD`: override dev defaults before any shared/production deployment.

---

## Troubleshooting

- **Celery worker ignores jobs**: Ensure `-Q celery,synthesis,evaluation` and `--pool=solo` (on Windows) are passed.
- **`401 Unauthorized` in browser**: Sign in at `/login` (sets `HttpOnly` `synthforge_access_token` cookie). If `APP_ENV=production` on plain HTTP `localhost`, cookies with `Secure=True` will not be sent.
- **Copilot returns `503` / `504`**: Verify Ollama is running (`Invoke-RestMethod http://localhost:11434/api/tags`) and `qwen3.5:4b` is available.

---

## Known Limitations

- **DP-VAE is experimental**: Runs with `secure_mode=False` (`dp_status="experimental"`) unless `torchcsprng` is installed and enabled. `detect_schema(df)` inspects input column types prior to DP-SGD.
- **Local storage**: `STORAGE_BACKEND=local` persists uploaded datasets and synthetic artifacts on local disk rather than S3.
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

- **ML Engine (`ml_engine/tests`):** `106 passed` (includes `39` v2 utility tests and `15` v3 repeated utility tests).
- **Backend (`backend/tests`):** `85 passed`.
- **Frontend (`frontend`):** `npx tsc --noEmit` passed; `npm run build` passed (`20/20` routes). Two pre-existing `react-hooks/set-state-in-effect` ESLint errors remain on lines 45 and 51 of `frontend/src/app/synthesis/page.tsx` (present since commit `a73ae86`).

---

## Additional Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — System diagrams, ERD, ML pipeline, AI Copilot, RBAC, tenant isolation, and privacy boundaries.
- [RELEASE.md](RELEASE.md) — Test commands, dated benchmark snapshots, and release checklist.
