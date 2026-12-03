import uuid

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import Organization, User
from app.services import privacy_service, synthesis_service
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(synthesis_service, "storage", temp_storage)
    monkeypatch.setattr(privacy_service, "storage", temp_storage)
    return TestClient(app)


@pytest.fixture()
def project_id(isolated_env):
    suffix = uuid.uuid4().hex[:8]
    r_user = isolated_env.post(
        "/api/v1/users/",
        json={
            "email": f"priv_{suffix}@synthforge.dev",
            "display_name": "Privacy Tester",
        },
    )
    assert r_user.status_code == 201
    user_id = uuid.UUID(r_user.json()["id"])

    r_org = isolated_env.post(
        "/api/v1/organizations/",
        json={
            "name": f"Privacy Org {suffix}",
            "owner_user_id": str(user_id),
        },
    )
    assert r_org.status_code == 201
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = isolated_env.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"Privacy Project {suffix}"},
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


def test_privacy_evaluation_workflow(isolated_env, project_id):
    rows = []
    for i in range(1, 51):
        age = 22 + (i % 40)
        salary = age * 1500 + (i % 5) * 1000
        high_risk = 1 if age > 42 else 0
        dept = "IT" if i % 2 == 0 else "HR"
        rows.append(f"{i},{age},{salary},{dept},{high_risk}")

    csv_bytes = (
        "customer_id,age,salary,department,high_risk\n" + "\n".join(rows) + "\n"
    ).encode("utf-8")

    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("privacy.csv", csv_bytes, "text/csv")},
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

    priv_res = isolated_env.post(
        f"/api/v1/synthesis-runs/{syn_run_id}/evaluate-privacy",
        json={
            "sensitive_columns": ["high_risk"],
            "quasi_identifier_columns": ["age", "salary", "department"],
            "random_seed": 42,
        },
    )
    assert priv_res.status_code == 201
    data = priv_res.json()
    priv_id = data["id"]

    assert data["status"] == "succeeded"
    assert "membership_inference" in data["risk_indicators"]
    assert "nearest_neighbor" in data["risk_indicators"]
    assert "attribute_inference" in data["risk_indicators"]
    assert data["results"]["membership_inference"]["applicable"] is True
    assert data["results"]["nearest_neighbor"]["applicable"] is True
    assert data["results"]["attribute_inference"]["applicable"] is True
    assert "do not establish differential privacy" in data["privacy_notice"].lower()

    detail = isolated_env.get(f"/api/v1/privacy-runs/{priv_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == priv_id

    listing = isolated_env.get(
        f"/api/v1/synthesis-runs/{syn_run_id}/privacy-evaluations"
    )
    assert listing.status_code == 200
    assert len(listing.json()) == 1

    missing = isolated_env.post(
        f"/api/v1/synthesis-runs/{uuid.uuid4()}/evaluate-privacy",
        json={},
    )
    assert missing.status_code == 404
