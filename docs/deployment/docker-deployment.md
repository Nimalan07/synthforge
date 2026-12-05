# Docker Deployment

`docker-compose.yml` manages the core infrastructure and observability stack:

| Service | Image | Port | Persistent Volume |
| --- | --- | --- | --- |
| `postgres` | `postgres:17-alpine` | `5433:5432` | `synthforge_postgres_data` |
| `redis` | `redis:7-alpine` | `6379:6379` | `synthforge_redis_data` |
| `mlflow` | `ghcr.io/mlflow/mlflow:v3.18.0` | `5000:5000` | `synthforge_mlflow_data` |
| `prometheus` | `prom/prometheus:v3.2.1` | `9090:9090` | `synthforge_prometheus_data` |
| `grafana` | `grafana/grafana:11.6.0` | `3001:3000` | `synthforge_grafana_data` |

## Common Operations

```powershell
# Start all services
docker compose up -d

# Check health
docker compose ps

# Restart containers without losing data
docker compose down
docker compose up -d
```

> **Warning**: Never run `docker compose down -v` against an environment with data you want to keep; `-v` deletes named volumes.
