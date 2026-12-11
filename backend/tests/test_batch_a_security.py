from types import SimpleNamespace
import uuid

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from app.api.v1 import mlops as mlops_module
from app.core.config import Settings
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.main import app
from app.models import (
    Dataset,
    Organization,
    OrganizationMember,
    Project,
    User,
)


def _fake_mlflow_run(
    run_id: str,
    tags: dict[str, str] | None = None,
    params: dict[str, str] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        info=SimpleNamespace(
            run_id=run_id,
            run_name=f"run_{run_id}",
            status="FINISHED",
            start_time=1700000000000,
            end_time=1700000001000,
        ),
        data=SimpleNamespace(
            tags=tags or {},
            params=params or {},
            metrics={"generation_duration_seconds": 1.25},
        ),
    )


def test_auth001_mlops_experiments_requires_auth_and_filters_by_org(monkeypatch):
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        user_a = User(email=f"ml_a_{suffix}@synthforge.dev", display_name="User A")
        user_b = User(email=f"ml_b_{suffix}@synthforge.dev", display_name="User B")
        user_no_org = User(email=f"ml_none_{suffix}@synthforge.dev", display_name="No Org")
        db.add_all([user_a, user_b, user_no_org])
        db.flush()

        org_a = Organization(name=f"MLOrgA {suffix}", created_by_user_id=user_a.id)
        org_b = Organization(name=f"MLOrgB {suffix}", created_by_user_id=user_b.id)
        db.add_all([org_a, org_b])
        db.flush()

        db.add_all(
            [
                OrganizationMember(organization_id=org_a.id, user_id=user_a.id, role="owner"),
                OrganizationMember(organization_id=org_b.id, user_id=user_b.id, role="owner"),
            ]
        )

        proj_a = Project(organization_id=org_a.id, name=f"ProjA {suffix}")
        proj_b = Project(organization_id=org_b.id, name=f"ProjB {suffix}")
        db.add_all([proj_a, proj_b])
        db.flush()

        ds_a = Dataset(
            project_id=proj_a.id,
            name=f"DsA {suffix}",
            original_filename="a.csv",
            storage_key=f"datasets/a_{suffix}.csv",
            file_format="csv",
            file_size_bytes=128,
            row_count=10,
            column_count=2,
        )
        ds_b = Dataset(
            project_id=proj_b.id,
            name=f"DsB {suffix}",
            original_filename="b.csv",
            storage_key=f"datasets/b_{suffix}.csv",
            file_format="csv",
            file_size_bytes=128,
            row_count=10,
            column_count=2,
        )
        db.add_all([ds_a, ds_b])
        db.commit()

        user_a_id = user_a.id
        user_a_email = user_a.email
        user_no_org_id = user_no_org.id
        user_no_org_email = user_no_org.email
        org_a_id = org_a.id
        org_b_id = org_b.id
        ds_a_id = ds_a.id
        ds_b_id = ds_b.id

    fake_runs = [
        _fake_mlflow_run("run-org-a-ds", tags={"dataset_id": str(ds_a_id)}),
        _fake_mlflow_run("run-org-a-tag", tags={"organization_id": str(org_a_id)}),
        _fake_mlflow_run("run-org-b-ds", tags={"dataset_id": str(ds_b_id)}),
        _fake_mlflow_run("run-org-b-tag", tags={"organization_id": str(org_b_id)}),
        _fake_mlflow_run("run-unscoped-historical", tags={"algorithm": "ctgan"}),
        _fake_mlflow_run(
            "run-spoofed-tag-mismatch",
            tags={"organization_id": str(org_a_id), "dataset_id": str(ds_b_id)},
        ),
        _fake_mlflow_run(
            "run-unknown-dataset",
            tags={"dataset_id": str(uuid.uuid4())},
        ),
    ]

    class FakeMLflowClient:
        def get_experiment_by_name(self, name: str):
            return SimpleNamespace(experiment_id="exp-1")

        def search_runs(self, experiment_ids, order_by, max_results):
            return fake_runs

    monkeypatch.setattr(mlops_module, "get_mlflow_client", lambda: FakeMLflowClient())

    with TestClient(app) as client:
        # Unauthenticated must fail closed with 401
        r_unauth = client.get("/api/v1/mlops/experiments")
        assert r_unauth.status_code == 401

        # Org A user sees only Org A runs (no Org B, no unscoped, no spoofed)
        token_a = create_access_token(str(user_a_id), user_a_email)
        r_a = client.get(
            "/api/v1/mlops/experiments",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert r_a.status_code == 200
        returned_ids = {r["run_id"] for r in r_a.json()["runs"]}
        assert returned_ids == {"run-org-a-ds", "run-org-a-tag"}

        # Cross-tenant organization_id filter is forbidden
        r_cross = client.get(
            f"/api/v1/mlops/experiments?organization_id={org_b_id}",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert r_cross.status_code == 403

        # User with no org memberships sees empty list (fail closed)
        token_none = create_access_token(str(user_no_org_id), user_no_org_email)
        r_none = client.get(
            "/api/v1/mlops/experiments",
            headers={"Authorization": f"Bearer {token_none}"},
        )
        assert r_none.status_code == 200
        assert r_none.json()["runs"] == []


def test_auth002_legacy_post_users_removed_and_register_preserved():
    suffix = uuid.uuid4().hex[:8]
    email = f"reg_{suffix}@synthforge.dev"

    with TestClient(app) as client:
        # Legacy unauthenticated POST /api/v1/users/ is removed
        r_legacy = client.post(
            "/api/v1/users/",
            json={"email": email, "display_name": "Legacy"},
        )
        assert r_legacy.status_code == 405

        # /api/v1/auth/register creates user (201) and preserves duplicate-email 409
        r_reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "display_name": "Registered User",
                "password": "StrongPassword123!",
            },
        )
        assert r_reg.status_code == 201

        r_dup = client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "display_name": "Duplicate User",
                "password": "StrongPassword123!",
            },
        )
        assert r_dup.status_code == 409
        assert r_dup.json()["detail"] == "Email already registered"


def test_auth003_production_rejects_default_and_weak_jwt_secret():
    # Production with dev default must fail
    with pytest.raises(ValidationError) as exc_default:
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY="synthforge-dev-jwt-secret-change-in-production",
        )
    assert "synthforge-dev-jwt-secret-change-in-production" not in exc_default.value.errors()[0]["msg"]

    # Production with short secret (< 32 chars) must fail
    short_secret = "too-short-secret"
    with pytest.raises(ValidationError) as exc_short:
        Settings(APP_ENV="production", JWT_SECRET_KEY=short_secret)
    assert short_secret not in exc_short.value.errors()[0]["msg"]

    # Production with strong >=32 char non-default secret and explicit prod origin/host succeeds
    strong_secret = "a" * 32
    prod_settings = Settings(
        APP_ENV="production",
        JWT_SECRET_KEY=strong_secret,
        DATABASE_URL="postgresql+psycopg://synthforge_prod:StrongPgPass123!@postgres:5432/synthforge_db",
        REDIS_URL="redis://:StrongRedisPass123!@redis:6379/0",
        CELERY_BROKER_URL="redis://:StrongRedisPass123!@redis:6379/0",
        CELERY_RESULT_BACKEND="redis://:StrongRedisPass123!@redis:6379/1",
        MLFLOW_TRACKING_URI="http://mlflow:5000",
        MLFLOW_BACKEND_STORE_URI="postgresql+psycopg2://mlflow:StrongMlflowPg123!@postgres:5432/mlflow_db",
        MLFLOW_TRACKING_USERNAME="synthforge_mlflow_svc",
        MLFLOW_TRACKING_PASSWORD="StrongMlflowPass123!",
        ALLOWED_HOSTS=["api.synthforge.io"],
        ALLOWED_ORIGINS=["https://app.synthforge.io"],
        TRUSTED_PROXY_CIDRS=["172.16.0.0/12"],
        METRICS_AUTH_TOKEN="metrics-prod-token-123456",
    )
    assert prod_settings.APP_ENV == "production"

    # Development with default secret continues to work
    dev_settings = Settings(
        APP_ENV="development",
        JWT_SECRET_KEY="synthforge-dev-jwt-secret-change-in-production",
    )
    assert dev_settings.APP_ENV == "development"
