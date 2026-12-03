import uuid

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import Organization, User
from app.services import synthesis_service, utility_service
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(synthesis_service, "storage", temp_storage)
    monkeypatch.setattr(utility_service, "storage", temp_storage)
    return TestClient(app)


@pytest.fixture()
def project_id(isolated_env):
    suffix = uuid.uuid4().hex[:8]
    r_user = isolated_env.post(
        "/api/v1/users/",
        json={
            "email": f"util_{suffix}@synthforge.dev",
            "display_name": "Utility Tester",
        },
    )
    assert r_user.status_code == 201
    user_id = uuid.UUID(r_user.json()["id"])

    r_org = isolated_env.post(
        "/api/v1/organizations/",
        json={
            "name": f"Utility Org {suffix}",
            "owner_user_id": str(user_id),
        },
    )
    assert r_org.status_code == 201
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = isolated_env.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"Utility Project {suffix}"},
    )
    assert r_proj.status_code == 201

    yield r_proj.json()["id"]

    with SessionLocal() as db:
        org = db.get(Organization, org_id)
        if org is not None:
            db.delete(org)
        user = db.get(User, user_id)
        if user is not None:
            db.delete(user)
        db.commit()


def test_utility_evaluation_workflow_and_validation(isolated_env, project_id):
    rows = []
    for i in range(1, 51):
        age = 22 + (i % 40)
        salary = age * 1500 + (i % 5) * 1000
        purchased = 1 if age > 40 else 0
        dept = "IT" if i % 2 == 0 else "HR"
        rows.append(f"{i},{age},{salary},{dept},{purchased}")

    csv_bytes = (
        "customer_id,age,salary,department,purchased\n" + "\n".join(rows) + "\n"
    ).encode("utf-8")

    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("utility.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201
    dataset_id = up.json()["id"]

    syn = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
        json={
            "algorithm": "gaussian_copula",
            "num_rows": 60,
            "random_seed": 42,
        },
    )
    assert syn.status_code == 201
    syn_run_id = syn.json()["id"]

    util_res = isolated_env.post(
        f"/api/v1/synthesis-runs/{syn_run_id}/evaluate-utility",
        json={
            "target_column": "purchased",
            "task_type": "auto",
            "model_family": "random_forest",
            "random_seed": 42,
        },
    )
    assert util_res.status_code == 201
    data = util_res.json()
    util_id = data["id"]

    assert data["status"] == "succeeded"
    assert data["task_type"] == "classification"
    assert 0.0 <= data["utility_score"] <= 100.0
    assert data["results"]["trtr"]["accuracy"] is not None
    assert data["results"]["tstr"]["f1"] is not None
    assert "does not establish privacy" in data["privacy_notice"].lower()

    detail = isolated_env.get(f"/api/v1/utility-runs/{util_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == util_id

    listing = isolated_env.get(
        f"/api/v1/synthesis-runs/{syn_run_id}/utility-evaluations"
    )
    assert listing.status_code == 200
    assert len(listing.json()) == 1

    # Missing target column -> 422
    bad_target = isolated_env.post(
        f"/api/v1/synthesis-runs/{syn_run_id}/evaluate-utility",
        json={"target_column": "nonexistent_col"},
    )
    assert bad_target.status_code == 422

    # Missing synthesis run -> 404
    missing_run = isolated_env.post(
        f"/api/v1/synthesis-runs/{uuid.uuid4()}/evaluate-utility",
        json={"target_column": "purchased"},
    )
    assert missing_run.status_code == 404
