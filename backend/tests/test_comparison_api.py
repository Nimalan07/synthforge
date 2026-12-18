import uuid

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import Organization, User
from app.services import (
    evaluation_service,
    privacy_service,
    synthesis_service,
    utility_service,
)
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage
from tests.auth_helpers import authenticate_test_client


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(synthesis_service, "storage", temp_storage)
    monkeypatch.setattr(synthesis_service, "log_synthesis_run", lambda payload: None)
    monkeypatch.setattr(evaluation_service, "storage", temp_storage)
    monkeypatch.setattr(utility_service, "storage", temp_storage)
    monkeypatch.setattr(utility_service, "log_evaluation_metrics", lambda run_id, metrics: None)
    monkeypatch.setattr(privacy_service, "storage", temp_storage)
    return TestClient(app)


@pytest.fixture()
def project_id(isolated_env):
    suffix = uuid.uuid4().hex[:8]
    user_id = authenticate_test_client(
        isolated_env,
        f"cmp_{suffix}@synthforge.dev",
        "Comparison Tester",
    )

    r_org = isolated_env.post(
        "/api/v1/organizations/",
        json={
            "name": f"Cmp Org {suffix}",
            "owner_user_id": str(user_id),
        },
    )
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = isolated_env.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"Cmp Project {suffix}"},
    )
    yield r_proj.json()["id"]

    with SessionLocal() as db:
        org = db.get(Organization, org_id)
        if org is not None:
            db.delete(org)
        user = db.get(User, user_id)
        if user is not None:
            db.delete(user)
        db.commit()


def test_compare_experiments_pareto_incomplete_and_cross_version_guard(
    isolated_env, project_id
):
    rows = [
        f"{i},{22 + (i % 40)},{(22 + (i % 40)) * 1500},{'IT' if i % 2 == 0 else 'HR'},{1 if (22 + (i % 40)) > 40 else 0}"
        for i in range(1, 51)
    ]
    csv_bytes = (
        "customer_id,age,salary,department,purchased\n" + "\n".join(rows) + "\n"
    ).encode("utf-8")

    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("cmp.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201
    dataset_id = up.json()["id"]

    # Run 1: Gaussian Copula with full fidelity + utility + privacy
    syn1 = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
        json={"algorithm": "gaussian_copula", "num_rows": 50, "random_seed": 1},
    )
    assert syn1.status_code == 201
    r1 = syn1.json()["id"]
    assert isolated_env.post(f"/api/v1/synthesis-runs/{r1}/evaluate").status_code == 201
    assert (
        isolated_env.post(
            f"/api/v1/synthesis-runs/{r1}/evaluate-utility",
            json={"target_column": "purchased"},
        ).status_code
        == 201
    )
    assert (
        isolated_env.post(
            f"/api/v1/synthesis-runs/{r1}/evaluate-privacy",
            json={"sensitive_columns": ["purchased"]},
        ).status_code
        == 201
    )

    # Run 2: Incomplete run (no evaluations yet)
    syn2 = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
        json={"algorithm": "tvae", "num_rows": 40, "random_seed": 2, "parameters": {"epochs": 2, "batch_size": 20}},
    )
    assert syn2.status_code == 201
    r2 = syn2.json()["id"]

    cmp_res = isolated_env.get(
        f"/api/v1/datasets/{dataset_id}/versions/1/compare?privacy_axis=mia_roc_auc"
    )
    assert cmp_res.status_code == 200
    body = cmp_res.json()
    assert body["total_runs"] == 2
    assert body["comparable_runs"] == 1
    assert body["pareto_frontier_ids"] == [r1]
    assert len(body["warnings"]) >= 1

    # Algorithm filter
    filtered = isolated_env.get(
        f"/api/v1/datasets/{dataset_id}/versions/1/compare?algorithm=gaussian_copula"
    )
    assert filtered.status_code == 200
    assert filtered.json()["total_runs"] == 1

    # Cross-version comparison guard: upload v2 and try comparing r1 against v2
    up_v2 = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions",
        files={"file": ("cmp_v2.csv", csv_bytes, "text/csv")},
    )
    assert up_v2.status_code == 201
    cross = isolated_env.get(
        f"/api/v1/datasets/{dataset_id}/versions/2/compare?run_ids={r1}"
    )
    assert cross.status_code == 422
