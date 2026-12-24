# SYNTHFORGE Architecture & Security

## 1. High-Level System Architecture

```mermaid
flowchart LR
  Internet["Client / Browser"] -->|HTTPS 443 TLS 1.2/1.3| Nginx["Nginx Reverse Proxy (:80/:443)"]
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

- **Network Isolation (`docker-compose.prod.yml`)**: Nginx is the sole service publishing host ports (`80`/`443`). `api` and `frontend` sit on `synthforge_app`; `postgres`, `redis`, `mlflow`, `prometheus`, `grafana`, `backup`, `migrate`, and all Celery workers/Beat sit on `synthforge_internal` (`internal: true`).

---

## 2. Database Design (ERD)

Managed via Alembic (`head: 5f1cd9f53b58`). Project-owned resources resolve their organization through `Project.organization_id`. Organization membership and other organization-level resources are authorized through their corresponding organization relationships.

```mermaid
erDiagram
  User ||--o{ OrganizationMember : "belongs to"
  Organization ||--o{ OrganizationMember : "has"
  Organization ||--o{ Project : "owns"
  Project ||--o{ Dataset : "contains"
  Dataset ||--o{ DatasetVersion : "has immutable versions"
  DatasetVersion ||--o{ ProfilingRun : "profiled by"
  DatasetVersion ||--o{ PreprocessingRun : "preprocessed by"
  DatasetVersion ||--o{ SynthesisRun : "synthesized by"
  DatasetVersion ||--o{ DPSynthesisRun : "dp-synthesized by"
  SynthesisRun ||--o{ EvaluationRun : "fidelity"
  SynthesisRun ||--o{ UtilityEvaluationRun : "utility"
  SynthesisRun ||--o{ PrivacyEvaluationRun : "privacy"
  DatasetVersion ||--o{ BackgroundJob : "tracked by"
```

---

## 3. Data Flow & ML Pipeline

```mermaid
flowchart TD
  Upload["Upload CSV / Parquet"] --> Validate["Validate Size, Schema & SHA-256"]
  Validate --> Version["Immutable DatasetVersion"]
  Version --> SynJob["BackgroundJob (queued -> running -> completed | failed)"]
  SynJob --> Gen["Gaussian Copula / CTGAN / TVAE / DP-VAE"]
  Gen --> Artifact["Synthetic Parquet/CSV + MLflow Run"]
  Artifact --> Fid["Fidelity (KS, Wasserstein, TVD, Corr, Missingness)"]
  Artifact --> Util["Utility (TSTR vs TRTR)"]
  Artifact --> Priv["Privacy Attacks (MIA, NN/DCR, Attribute Inference)"]
  Fid & Util & Priv --> Lab["Trade-off Lab & Pareto Frontier"]
  Fid & Util & Priv --> Copilot["LangGraph AI Copilot"]
```

- **Background Jobs & Queue Separation**: `BackgroundJob` persists `progress` (`0–100`), `current_stage`, `last_heartbeat_at`, `retry_count`, and DB-backed `idempotency_key` in PostgreSQL. Workloads are routed across four dedicated queues (`cpu_synthesis`, `isolated_training`, `evaluation`, `maintenance`), with Celery Beat scheduling stale-job recovery and DP-VAE execution guarded by PostgreSQL session-level advisory locks.
- **Storage Security (`LocalStorage`)**: Shared `synthforge-storage` group (`GID 10005`) enforces `2750` directories and `0640` files set prior to atomic `os.replace()` (with same-parent `EXDEV` fallback and cleanup). The `backup` container (`UID 10002`) mounts `/app/storage` read-only (`:ro`).
- **MLflow Isolation**: Only config, duration, and aggregate metrics are logged — never raw dataset rows. Production MLflow runs with Basic Auth and PostgreSQL (`mlflow_db`).

---

## 4. AI Copilot Architecture

- **Orchestration**: `backend/app/services/copilot/graph.py` compiles a LangGraph `StateGraph` (`retrieve_context -> route_intent -> [fidelity_agent | privacy_agent | utility_agent | recommendation_agent | generate_answer] -> END`).
- **Implemented Security Controls (covered by `backend/tests/test_copilot_security.py` and `test_copilot_api.py`)**:
  - Graph definition omits `ToolNode`, `bind_tools`, SQL execution, and filesystem tools.
  - `POST /api/v1/copilot/chat` enforces JWT + `OrganizationMember` authorization prior to `invoke_copilot(...)`.
  - Missing evaluations return deterministic responses without invoking the LLM.
  - Non-DP and unverified DP runs append `PRIVACY_BOUNDARY_CAVEAT`.
  - Input is capped at 2,000 chars with null-byte rejection; `<script>` / `<iframe>` tags are stripped from LLM output by `sanitize_copilot_output(...)`.

---

## 5. Authentication, RBAC & Tenant Isolation

```mermaid
flowchart TD
  Req["Incoming Request"] --> Auth["Verify JWT (Bearer or HttpOnly Cookie)"]
  Auth -->|Invalid / Missing / Inactive| E401["401 Unauthorized"]
  Auth -->|Valid| Member["Resolve Org & Verify OrganizationMember"]
  Member -->|Not Member| E403["403 Forbidden"]
  Member -->|Role Allowed?| Exec["Execute Operation"]
  Member -->|No| E403
```

| Operation | `owner` | `admin` | `member` | `viewer` |
| --- | --- | --- | --- | --- |
| Read datasets, runs, jobs, Copilot | Yes | Yes | Yes | Yes |
| Upload datasets, run synthesis/evaluations/jobs | Yes | Yes | Yes | No (`403`) |
| Manage organization members | Yes | Yes | No (`403`) | No (`403`) |
| Grant/modify/remove `owner` role | Yes | No (`403`) | No (`403`) | No (`403`) |

- `backend/app/core/tenant.py` resolves resource ownership from PostgreSQL (`Project.organization_id`) rather than trusting client-supplied `organization_id`.
- Global list endpoints filter strictly by `get_user_organization_ids(db, current_user.id)`.
- Last-owner demotion/removal is blocked (`400`).
- Edge and API protections enforce Redis-backed login/registration rate limiting, `jti` JWT revocation on logout, CSRF (`X-CSRF-Token` + `X-Requested-With`) for cookie-authenticated mutations, `TrustedHostMiddleware`, `TRUSTED_PROXY_CIDRS` validation, and Next.js nonce-based CSP headers.

---

## 6. Differential Privacy & Privacy Boundaries

- **Standard Generators** (`gaussian_copula`, `ctgan`, `tvae`) are **not** differentially private and never receive `dp_verified`.
- **DP-VAE** (`dp_vae`) uses Opacus `1.6.0` DP-SGD (`PrivacyEngine`), per-sample gradient clipping, calibrated Gaussian noise, `DPDataLoader` sampling, and RDP accounting (`get_epsilon(delta)`).
- `DPVAESynthesizer.fit()` rejects `delta >= 1 / N` (minimum sanity bound, not a universal sufficiency proof) and `DPTabularPreprocessor` rejects inverted `numerical_bounds` (`low >= high`) and missing `categorical_vocabularies`.
- `dp_status` stays `"experimental"` when `secure_mode=False`, and API inputs cannot override `dp_status`, `achieved_epsilon`, or accountant metadata.
- **Cumulative Privacy Accounting**: Multiple DP releases on the same `DatasetVersion` track `reserved` vs. `released` epsilon, using Opacus RDP replay for compatible runs and conservative sequential fallback when accountant metadata differs.

---

## 7. Utility Evaluation v3 (Repeated Holdout) Architecture

- **ML Engine (`ml_engine/src/synthforge_engine/utility/`)**:
  - **Preserved v2 core (`evaluator.py`, `metrics.py`, `preprocessing.py`, `schemas.py`)**: `evaluate_utility_dataframes(...)` and `evaluate_utility_files(...)` remain the single-split engine (fit `LabelEncoder` and feature preprocessors on training splits only; MAE-based regression ratio; `macro_f1` classification metric; sample-size reliability indicators).
  - **v3 orchestrator (`repeated.py`)**: `RepeatedUtilityConfig` validates `n_splits` (`1–30`) and optional `seeds` (rejecting empty lists, duplicates, and count mismatches). `evaluate_utility_repeated_dataframes(...)` delegates each seed to the v2 evaluator, aggregates descriptive stats (`mean`, sample `std` with `ddof=1` requiring `>= 2` successful splits, `min`, `max`, `iqr`), computes positive-is-better paired differences (`tstr_macro_f1 - trtr_macro_f1` or `trtr_mae - tstr_mae` plus separate `r2_diff`), tracks `failed_splits` without zero-score substitution, and records `stability_label` heuristics and `statistical_limitations`.
- **v2 Compatibility Path**: When `n_splits == 1` and `seeds is None`, both `repeated.py` and `backend/app/services/utility_service.py` route directly to `evaluate_utility_files(...)` / `evaluate_utility_dataframes(...)`, preserving the exact v2 response and MLflow metrics.
- **Backend Schema & Persistence (`backend/app/schemas/utility.py`, `backend/app/services/utility_service.py`)**:
  - `UtilityEvaluationRequest` adds optional `n_splits` (`default=1, ge=1, le=30`) and `seeds` with a Pydantic `model_validator`.
  - Repeated runs persist mean `utility_score`, mean `tstr_to_trtr_ratio`, and the full `repeated_evaluation` payload inside the existing `UtilityEvaluationRun.results` JSON column (no Alembic migration required).
- **Frontend Flow (`frontend/src/lib/types.ts`, `frontend/src/lib/api.ts`, `frontend/src/app/synthesis/page.tsx`, `frontend/src/app/utility/[id]/page.tsx`)**:
  - `synthesis/page.tsx` defaults to `1` split (v2 path) and validates optional split counts (`1–30`) and comma-separated explicit seeds client-side before calling `api.runUtilityEvaluation`.
  - `utility/[id]/page.tsx` renders both legacy v2 runs and optional `repeated_evaluation` summaries (`mean ± std`, heuristic stability badge, win/near-parity rates, paired differences, per-split table, failed splits, and statistical limitations).

---

## 8. Backup, Recovery & Operational Boundaries

- **Encrypted Local Backups (`infra/backup/`)**: Daily automated backups (`backup_data` volume) capture `synthforge_db`, `mlflow_db`, `roles.sql`, `/app/storage`, and `/mlflow/artifacts`, encrypted client-side with `AES-256-GCM` (`PBKDF2-HMAC-SHA256`, 600,000 iterations, `SFBK01` header), SHA-256 verified in staging before atomic promotion, and pruned on a `7 daily / 4 weekly / 6 monthly` schedule (always retaining the latest completed backup).
- **Pre-Migration & Restore Safety**: `migrate.py` blocks production `alembic upgrade head` unless a verified encrypted backup exists (or `MIGRATION_ALLOW_WITHOUT_BACKUP=true` is explicitly set), and `backup_manager.py restore` validates SHA-256 checksums in a `0700` temp directory before running `pg_restore --single-transaction`.
- **Documented Scope & Limitations**:
  - **Local-only backups**: Offsite cloud replication is intentionally excluded from deployment scope.
  - **Experimental DP-VAE**: Uses `secure_mode=False` (`dp_status="experimental"`).
  - **Container Base OS CVEs**: Trivy scans show `0 CRITICAL` and `0` Python package vulnerabilities, with `11` distinct unfixed upstream Debian 13 `HIGH` OS CVEs (`47` findings) documented and mitigated via non-root execution, internal network isolation, and PostgreSQL (no SQLite) usage.
