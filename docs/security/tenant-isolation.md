# Tenant Isolation

Every organization-scoped resource resolves to `Project.organization_id` via `backend/app/core/tenant.py` and is verified against `OrganizationMember` for the authenticated JWT user:

- `authorize_project`, `authorize_dataset`, `authorize_dataset_version`
- `authorize_profiling_run`, `authorize_preprocessing_run`
- `authorize_synthesis_run`, `authorize_dp_run`
- `authorize_evaluation_run`, `authorize_utility_run`, `authorize_privacy_run`
- `authorize_background_job`

## Key Guarantees

1. Client-supplied `organization_id` or `X-Organization-Id` headers never grant access without a matching `OrganizationMember` row; mismatched IDs return `403`.
2. Global list endpoints (`/organizations/`, `/synthesis-runs`, `/dp-runs`, `/evaluation-runs`, `/utility-runs`, `/privacy-runs`, `/jobs`) filter strictly by `get_user_organization_ids(db, current_user.id)`.
3. Organization creation sets `created_by_user_id = current_user.id` and assigns the caller as `owner`.
