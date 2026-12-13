# SYNTHFORGE CI/CD Architecture & Audit (Phase 4.6-A)

## 1. Existing CI/CD Infrastructure

- **GitHub Actions:** None (`.github/` does not exist).
- **Git Baseline (at audit):** Branch `main` at `354ff76` (ahead 4 of `origin/main`); uncommitted Phase 4.5 observability changes present in working tree; protected tag `utility-evaluation-v3` at `02b3f630b09aa834cda9bb331ddce9542d3d53b7`.
- **Gap:** All testing, linting, security checks, Docker builds, and deployment validations are currently manual.

## 2. Current Testing Commands

| Component | Working Dir | Command | Notes |
|---|---|---|---|
| **Backend** | `backend/` | `pytest -q` | 159 tests; uses `backend/requirements.txt` + `ml_engine`; integration tests use isolated Postgres 17 / Redis 7 / Docker |
| **ML Engine** | `ml_engine/` | `pytest -q` | 115 tests; CPU-only PyTorch + Opacus 1.6.0 (no GPU required; DP-VAE remains `experimental`) |
| **Frontend Lint** | `frontend/` | `npm run lint` | ESLint 9 (`eslint-config-next` 16.4.6) |
| **Frontend Types** | `frontend/` | `npx tsc --noEmit` | TypeScript 5 |
| **Frontend Build** | `frontend/` | `NEXT_PUBLIC_API_URL=/api/v1 npm run build` | Next.js 16 standalone build (21 routes) |
| **Alembic Migrations** | `backend/` | `alembic upgrade head` | Head `5f1cd9f53b58`; validated against disposable Postgres 17 in CI |
| **Infra Validation** | repo root | `docker compose -f docker-compose.yml config -q` & `promtool check config/rules` | Validates Compose, Nginx, Prometheus, and Grafana JSON |

## 3. Docker Build Strategy

- **Images:**
  1. `synthforge-backend` ([backend/Dockerfile](file:///C:/Users/HP/synthforge/backend/Dockerfile)): Shared by `api`, `migrate`, `worker-cpu`, `worker-isolated`, `worker-eval`, `worker-maintenance`, `celery-beat`. Python `3.13-slim`, CPU-only PyTorch (`download.pytorch.org/whl/cpu`), pinned `backend/requirements.txt`, non-root `appuser` (UID 10001).
  2. `synthforge-frontend` ([frontend/Dockerfile](file:///C:/Users/HP/synthforge/frontend/Dockerfile)): Node `22-alpine`, `npm ci`, `NEXT_PUBLIC_API_URL=/api/v1`, standalone output, non-root `nextjs` (UID 10001).
  3. `synthforge-mlflow` ([infra/mlflow/Dockerfile](file:///C:/Users/HP/synthforge/infra/mlflow/Dockerfile)): `ghcr.io/mlflow/mlflow:v3.18.0`, `mlflow[auth]==3.18.0`, `psycopg2-binary`, non-root `mlflow` (UID 10001).
  4. `synthforge-backup` ([infra/backup/Dockerfile](file:///C:/Users/HP/synthforge/infra/backup/Dockerfile)): `postgres:17-alpine`, `python3`, `py3-cryptography`, non-root `backup` (UID 10002).
- **Registry & Tagging:** GitHub Container Registry (`ghcr.io/<owner>/synthforge-<service>:<commit-sha>`), immutable SHA tags, no `latest`-only reliance, no secrets in `ARG` or image layers.
- **Reproducibility Note:** `backend/Dockerfile` installs unpinned `torch` from the CPU index; pinning or constraining `torch` version in CI/Dockerfile improves bit-for-bit reproducibility.

## 4. Security Gaps Identified

1. No automated Python (`pip-audit`) or npm (`npm audit`) vulnerability scanning.
2. No automated secret scanning (`gitleaks`) on PRs and pushes.
3. No container image vulnerability scanning (`trivy`) prior to GHCR publication.
4. No GitHub Actions workflow permission boundaries or Environment approval gates (`staging`, `production`).

## 5. Deployment Architecture

- **Staging (`deploy-staging.yml`):** Protected GitHub Environment `staging`; triggered only after CI + security + Docker build pass on `main`; deploys immutable SHA-tagged images, runs pre-migration backup + `migrate` (`alembic upgrade head`), waits for healthchecks (`/api/v1/health/live`, `/api/v1/health/ready`, `/api/health`, Redis, Celery workers, MLflow, Prometheus, Grafana), and executes smoke checks.
- **Production (`deploy-production.yml`):** Protected GitHub Environment `production` requiring manual human approval; triggered by `workflow_dispatch` / release tag with explicit approved commit SHA; verifies CI & image SHA provenance (never rebuilds), validates production secrets & recent backup, runs `migrate`, verifies healthchecks, and preserves previous image SHA for rollback.

## 6. Secret Management Requirements

- Zero secrets in workflows, Dockerfiles, or frontend `NEXT_PUBLIC_*` build args.
- Separate GitHub Environment secrets for `staging` and `production` (`POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `JWT_SECRET_KEY`, `METRICS_AUTH_TOKEN`, `MLFLOW_*`, `BACKUP_ENCRYPTION_KEY`, `TLS_CERTS_DIR`, deploy host SSH/runner credentials).
- Fork pull requests must never receive deployment or GHCR write credentials (`pull_request_target` prohibited).

## 7. Recommended GitHub Actions Workflow Design

1. `.github/workflows/ci.yml`: `backend-tests`, `ml-engine-tests`, `frontend-checks`, `migration-validation`, `infra-validation`, and `ci-gate` (`needs:` all jobs).
2. `.github/workflows/security.yml` (or integrated security jobs): `python-vuln-scan`, `npm-vuln-scan`, `secret-scan`.
3. `.github/workflows/docker-build.yml`: Builds all 4 images, runs Trivy container scan, verifies startup/health, and publishes SHA-tagged images to GHCR only on `main` after gates pass.
4. `.github/workflows/deploy-staging.yml`: Deploys immutable SHA images to `staging` environment and runs post-deploy health/smoke checks.
5. `.github/workflows/deploy-production.yml`: Design-only manual/release workflow with `production` Environment approval, SHA verification, backup check, migration, and rollback guidance.

## 8. Failure & Rollback Strategy

- **CI / Security / Scan Failure:** Blocks GHCR publication and all downstream deployments.
- **Migration Failure:** `migrate` exits non-zero, blocking `api` and worker startup; **never** runs `alembic downgrade`; preserves `postgres_data` and `storage_data`.
- **App Rollout Failure:** Re-deploy previous known-good immutable image SHA; if schema changed incompatibly, restore the verified pre-migration backup via `infra/backup/backup_manager.py restore`.

## 9. Risks & Recommendations

- **Action pinning:** Pin third-party GitHub Actions to commit SHAs or verified major tags per `docs/operations/security-scanning-policy.md`.
- **Self-hosted / SSH staging runner:** Staging and production deployment jobs depend on configured environment secrets and target host connectivity; structural validation and failure-gate tests will be run locally in Phase 4.6-G/H.
