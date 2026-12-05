# Local Development Setup

## Prerequisites

- Python 3.13+
- Node.js 20+ & npm
- Docker Desktop (for PostgreSQL, Redis, MLflow, Prometheus, Grafana)
- Ollama (`qwen3.5:4b` pulled locally via `ollama pull qwen3.5:4b`)

## 1. Start Infrastructure Containers

```powershell
cd C:\Users\HP\synthforge
Copy-Item .env.example .env
docker compose up -d
```

## 2. Backend & ML Engine Setup

```powershell
cd C:\Users\HP\synthforge\backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e ..\ml_engine
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## 3. Celery Background Worker

```powershell
cd C:\Users\HP\synthforge\backend
.\venv\Scripts\celery.exe -A app.workers.celery_app:celery_app worker --loglevel=INFO --pool=solo -Q celery,synthesis,evaluation
```

## 4. Frontend Setup

```powershell
cd C:\Users\HP\synthforge\frontend
npm install
npm run dev
```

Access:
- Frontend UI: `http://localhost:3000`
- FastAPI Swagger: `http://127.0.0.1:8000/docs`
- MLflow UI: `http://localhost:5000`
- Prometheus: `http://localhost:9090`
- Grafana: `http://localhost:3001`
