# Database Design

SYNTHFORGE stores all workspace, dataset, experiment, evaluation, and background job state in PostgreSQL 17, managed via Alembic migrations (head: `dafec81f593a`).

## Entity-Relationship Diagram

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
  SynthesisRun ||--o{ EvaluationRun : "fidelity evaluated by"
  SynthesisRun ||--o{ UtilityEvaluationRun : "utility evaluated by"
  SynthesisRun ||--o{ PrivacyEvaluationRun : "privacy evaluated by"
  DatasetVersion ||--o{ BackgroundJob : "referenced by"
```

## Key Design Rules

- **Immutable Dataset Versions**: Every upload creates a new `DatasetVersion` with SHA-256 hash, row/column counts, and storage key.
- **Database-Backed Background Jobs**: `BackgroundJob` tracks `queued -> running -> completed | failed` in PostgreSQL rather than relying solely on Redis/Celery.
- **Tenant Ownership Chain**: Every resource resolves back to `Project.organization_id` and is authorized against `OrganizationMember`.
