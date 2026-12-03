import uuid

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import Organization, User
from app.services import evaluation_service, synthesis_service
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(synthesis_service, "storage", temp_storage)
    monkeypatch.setattr(evaluation_service, "storage", temp_storage)
    return TestClient(app)


@pytest.fixture()
def project_id(isolated_env):
    suffix = uuid.uuid4().hex[:8]
    r_user = isolated_env.post(
        "/api/v1/users/",
        json={
            "email": f"eval_{suffix}@synthforge.dev",
            "display_name": "Eval Tester",
        },
    )
    assert r_user.status_code == 201
    user_id = uuid.UUID(r_user.json()["id"])

    r_org = isolated_env.post(
        "/api/v1/organizations/",
        json={
            "name": f"Eval Org {suffix}",
            "owner_user_id": str(user_id),
        },
    )
    assert r_org.status_code == 201
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = isolated_env.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"Eval Project {suffix}"},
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


def test_end_to_end_upload_synthesize_evaluate_retrieve(isolated_env, project_id):
    csv_bytes = (
        b"customer_id,age,salary,department\n"
        b"1,22,25000,IT\n"
        b"2,25,35000,HR\n"
        b"3,29,50000,IT\n"
        b"4,35,70000,Finance\n"
        b"5,42,90000,HR\n"
        b"6,31,48000,IT\n"
        b"7,46,85000,Finance\n"
        b"8,27,39000,HR\n"
        b"9,38,76000,IT\n"
        b"10,44,88000,Finance\n"
    )
    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("employees.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201
    dataset_id = up.json()["id"]

    syn = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
        json={
            "algorithm": "gaussian_copula",
            "num_rows": 50,
            "random_seed": 42,
        },
    )
    assert syn.status_code == 201
    syn_run_id = syn.json()["id"]

    ev = isolated_env.post(f"/api/v1/synthesis-runs/{syn_run_id}/evaluate")
    assert ev.status_code == 201
    ev_data = ev.json()
    eval_id = ev_data["id"]

    assert ev_data["status"] == "succeeded"
    assert 0.0 <= ev_data["overall_score"] <= 100.0
    assert ev_data["metrics"]["numerical_similarity"] is not None
    assert ev_data["metrics"]["categorical_similarity"] is not None
    assert ev_data["metrics"]["correlation_similarity"] is not None
    assert ev_data["metrics"]["missingness_similarity"] is not None
    assert "privacy" in ev_data["privacy_notice"].lower()

    # Retrieve single evaluation and list evaluations for synthesis run
    detail = isolated_env.get(f"/api/v1/evaluation-runs/{eval_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == eval_id

    listing = isolated_env.get(f"/api/v1/synthesis-runs/{syn_run_id}/evaluations")
    assert listing.status_code == 200
    assert len(listing.json()) == 1


def test_evaluate_missing_or_failed_synthesis_run(isolated_env, project_id):
    missing = isolated_env.post(f"/api/v1/synthesis-runs/{uuid.uuid4()}/evaluate")
    assert missing.status_code == 404

    # Create a failed synthesis run (only identifier column)
    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("ids.csv", b"customer_id\n1\n2\n3\n", "text/csv")},
    )
    dataset_id = up.json()["id"]
    isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
        json={"algorithm": "gaussian_copula", "num_rows": 10},
    )
    runs = isolated_env.get(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesis-runs"
    ).json()
    failed_id = runs[0]["id"]

    res = isolated_env.post(f"/api/v1/synthesis-runs/{failed_id}/evaluate")
    assert res.status_code == 422
