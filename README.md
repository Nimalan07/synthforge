# SYNTHFORGE

**Synthetic Tabular Data Generation, Privacy Evaluation, MLOps & Local AI Copilot Platform**

SYNTHFORGE generates synthetic tabular datasets using statistical and deep-learning models, evaluates them across statistical fidelity, downstream ML utility (TSTR vs TRTR), and empirical privacy attacks, tracks experiments in MLflow, runs async jobs with Celery + Redis, monitors infrastructure with Prometheus + Grafana, and explains results through a grounded LangGraph + Ollama AI Copilot.

---

## Core Features

- **Synthesis Engines**: Gaussian Copula, CTGAN, TVAE, and experimental DP-VAE (Opacus `1.6.0` DP-SGD).
- **3-Dimensional Evaluation**:
  - **Statistical Fidelity**: KS, Wasserstein, TVD, category coverage, correlation, and missingness similarity.
  - **Downstream ML Utility**: TSTR (Train on Synthetic, Test on Real) vs TRTR for classification (`accuracy`, `precision`, `recall`, `f1`, `roc_auc`) and regression (`mae`, `rmse`, `r2`).
  - **Empirical Privacy Risk**: Membership Inference Attack (MIA), Nearest-Neighbor DCR, and Attribute Inference.
- **Trade-off Lab**: Multi-run comparison and Pareto frontier analysis on immutable dataset versions.
- **MLOps & Monitoring**: MLflow (`:5000`), Celery + Redis persistent background jobs (`BackgroundJob` in PostgreSQL), Prometheus (`:9090`), and Grafana 8-panel dashboard (`:3001`).
- **AI Copilot**: LangGraph + local Ollama (`qwen3.5:4b`) with Fidelity, Privacy, Utility, and Recommendation agents grounded in PostgreSQL experiment metadata.
- **Security**: Argon2 password hashing (`pwdlib`), JWT + `HttpOnly` cookie sessions (`PyJWT`), 4-role RBAC (`owner`, `admin`, `member`, `viewer`), and strict organization-scoped tenant isolation.

---

## Local Installation

### Prerequisites
- Python 3.13+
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

## Additional Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — System diagrams, ERD, ML pipeline, AI Copilot, RBAC, tenant isolation, and privacy boundaries.
- [RELEASE.md](RELEASE.md) — Test commands, dated benchmark snapshots, and release checklist.
