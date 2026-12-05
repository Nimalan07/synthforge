# Environment Variables

Copy `.env.example` to `.env` for local development. **Never commit `.env` or production secrets to Git.**

| Variable | Development Default | Production Requirement |
| --- | --- | --- |
| `APP_NAME` | `SYNTHFORGE` | `SYNTHFORGE` |
| `APP_ENV` | `development` | Set to `production` (enables `Secure=True` on HttpOnly auth cookies) |
| `DATABASE_URL` | `postgresql+psycopg://synthforge:synthforge_dev_only@localhost:5433/synthforge_db` | Use strong rotated password and TLS |
| `POSTGRES_PASSWORD` | `synthforge_dev_only` | Override with strong secret |
| `JWT_SECRET_KEY` | `synthforge-dev-jwt-secret-change-in-production` | Replace with 32+ byte random secret |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | Tune per security policy |
| `REDIS_URL` | `redis://localhost:6379/0` | Use authenticated/TLS Redis |
| `CELERY_BROKER_URL` | `redis://localhost:6379/0` | Match Redis broker |
| `CELERY_RESULT_BACKEND` | `redis://localhost:6379/1` | Match Redis backend |
| `MLFLOW_TRACKING_URI` | `http://localhost:5000` | Internal/authenticated tracking URI |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Internal Ollama endpoint |
| `OLLAMA_MODEL` | `qwen3.5:4b` | Local reasoning model |
| `GRAFANA_ADMIN_USER` | `admin` | Change in production |
| `GRAFANA_ADMIN_PASSWORD` | `synthforge_dev_only` | Replace with strong secret |
