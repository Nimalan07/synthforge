# System Architecture

SYNTHFORGE is a multi-tenant synthetic tabular data generation, evaluation, differential privacy research, MLOps, and AI-assisted analysis platform.

## High-Level System Architecture

```mermaid
flowchart LR
  User["Browser / Next.js 16 Frontend (:3000)"] -->|HttpOnly JWT Cookie + CORS| API["FastAPI Backend (:8000)"]
  API --> Auth["JWT + Argon2 + RBAC (tenant.py)"]
  API --> PG[("PostgreSQL 17 (:5433)")]
  API --> Storage[("Local Artifact Storage")]
  API -->|Enqueue job_id| Redis[("Redis 7 (:6379)")]
  Redis --> Celery["Celery Worker (--pool=solo)"]
  Celery --> Engine["synthforge_engine (Copula, CTGAN, TVAE, DP-VAE, Eval)"]
  Celery --> PG
  Celery --> Storage
  API & Celery -->|Experiment Params & Metrics| MLflow["MLflow Tracking (:5000)"]
  API -->|LangGraph + Context| Ollama["Local Ollama (qwen3.5:4b :11434)"]
```

## MLOps & Monitoring Architecture

```mermaid
flowchart LR
  API["FastAPI /metrics (:8000)"] --> Prom["Prometheus (:9090)"]
  Worker["Celery Worker /metrics (:9101)"] --> Prom
  Prom --> Grafana["Grafana (:3001)"]
  API -->|Health Probes| MLOps["/api/v1/mlops/status"]
```

## Core Components

- **Frontend (`frontend/`)**: Next.js 16 App Router (20 routes) with HttpOnly cookie authentication, protected `DashboardLayout`, Workspace/Datasets, Synthetic Data Studio, DP Studio, Trade-off Lab, Background Jobs, Experiments, Monitoring, and AI Copilot.
- **Backend (`backend/`)**: FastAPI (`0.165.0`) + SQLAlchemy (`2.1.9`) + Alembic (`1.20.1`) + Celery (`5.7.0`) + LangGraph (`1.2.25`).
- **ML Engine (`ml_engine/`)**: Deterministic tabular ingestion, profiling, preprocessing, synthesis (`gaussian_copula`, `ctgan`, `tvae`, experimental `dp_vae` with Opacus `1.6.0`), fidelity, TSTR/TRTR utility, and empirical privacy attack evaluation.
