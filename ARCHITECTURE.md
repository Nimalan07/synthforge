# SYNTHFORGE Architecture & Security

## 1. High-Level System Architecture

```mermaid
flowchart LR
  User["Browser / Next.js 16 (:3000)"] -->|HttpOnly JWT Cookie| API["FastAPI (:8000)"]
  API --> Auth["JWT + Argon2 + RBAC (tenant.py)"]
  API --> PG[("PostgreSQL 17 (:5433)")]
  API --> Storage[("Local Artifact Storage")]
  API -->|Enqueue job_id| Redis[("Redis 7 (:6379)")]
  Redis --> Celery["Celery Worker (--pool=solo)"]
  Celery --> Engine["synthforge_engine (Copula, CTGAN, TVAE, DP-VAE, Eval)"]
  Celery --> PG
  Celery --> Storage
  API & Celery -->|Params & Metrics| MLflow["MLflow (:5000)"]
  API -->|LangGraph| Ollama["Local Ollama (qwen3.5:4b :11434)"]
  API & Celery -->|/metrics| Prom["Prometheus (:9090)"] --> Grafana["Grafana (:3001)"]
```

---

## 2. Database Design (ERD)

Managed via Alembic (`head: dafec81f593a`). Every resource resolves back to `Project.organization_id`.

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

- **Background Jobs**: `BackgroundJob` stores state in PostgreSQL. Workers claim jobs atomically (`queued -> running`), support `task_reject_on_worker_lost=True`, and provide `recover_stale_running_jobs` for crashed workers.
- **MLflow Isolation**: Only config, duration, and aggregate metrics are logged — never raw dataset rows.

---

## 4. AI Copilot Architecture

- **Orchestration**: `backend/app/services/copilot/graph.py` compiles a LangGraph `StateGraph` (`retrieve_context -> route_intent -> [fidelity_agent | privacy_agent | utility_agent | recommendation_agent | generate_answer] -> END`).
- **Security Boundaries**:
  - Zero `ToolNode`, `bind_tools`, SQL execution, or filesystem tools.
  - Pre-LLM authorization: `POST /api/v1/copilot/chat` enforces JWT + `OrganizationMember` before `llm.invoke()`.
  - Missing evaluations return deterministic responses without invoking the LLM.
  - Non-DP and unverified DP runs enforce `PRIVACY_BOUNDARY_CAVEAT`.
  - Input capped at 2,000 chars with null-byte rejection; `<script>` / `<iframe>` tags stripped from LLM output.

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

---

## 6. Differential Privacy & Privacy Boundaries

- **Standard Generators** (`gaussian_copula`, `ctgan`, `tvae`) are **not** differentially private and never receive `dp_verified`.
- **DP-VAE** (`dp_vae`) uses Opacus `1.6.0` DP-SGD (`PrivacyEngine`), per-sample gradient clipping, calibrated Gaussian noise, `DPDataLoader` sampling, and RDP accounting (`get_epsilon(delta)`).
- `DPVAESynthesizer.fit()` rejects `delta >= 1 / N` (minimum sanity bound, not a universal sufficiency proof) and `DPTabularPreprocessor` rejects inverted `numerical_bounds` (`low >= high`) and missing `categorical_vocabularies`.
- `dp_status` stays `"experimental"` when `secure_mode=False`, and API inputs cannot override `dp_status`, `achieved_epsilon`, or accountant metadata.
