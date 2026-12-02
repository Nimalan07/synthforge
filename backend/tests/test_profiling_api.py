import uuid

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import Organization, User
from app.services import profiling_service
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(profiling_service, "storage", temp_storage)
    return TestClient(app)


@pytest.fixture()
def project_id(isolated_env):
    suffix = uuid.uuid4().hex[:8]
    r_user = isolated_env.post(
        "/api/v1/users/",
        json={
            "email": f"prof_{suffix}@synthforge.dev",
            "display_name": "Profiler Tester",
        },
    )
    assert r_user.status_code == 201
    user_id = uuid.UUID(r_user.json()["id"])

    r_org = isolated_env.post(
        "/api/v1/organizations/",
        json={
            "name": f"Profiling Org {suffix}",
            "owner_user_id": str(user_id),
        },
    )
    assert r_org.status_code == 201
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = isolated_env.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"Profiling Project {suffix}"},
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


def test_upload_profile_store_retrieve_workflow(isolated_env, project_id):
    csv_bytes = (
        b"customer_id,age,income,gender,purchased,email\n"
        b"1,22,25000,Male,0,a@example.com\n"
        b"2,35,55000,Female,1,b@example.com\n"
        b"3,29,42000,Male,1,c@example.com\n"
        b"4,45,78000,Female,0,d@example.com\n"
        b"5,31,48000,Male,1,e@example.com\n"
    )
    upload_res = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("customers.csv", csv_bytes, "text/csv")},
    )
    assert upload_res.status_code == 201
    dataset_id = upload_res.json()["id"]

    # Trigger first profiling run
    prof_res = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/profile"
    )
    assert prof_res.status_code == 201
    prof_data = prof_res.json()
    assert prof_data["status"] == "succeeded"
    run_id_1 = prof_data["id"]

    report = prof_data["report"]
    assert report["dimensions"] == {"row_count": 5, "column_count": 6}
    assert report["schema"]["customer_id"]["inferred_type"] == "identifier"
    assert report["schema"]["age"]["inferred_type"] == "numerical"
    assert report["schema"]["gender"]["inferred_type"] == "categorical"
    assert report["schema"]["purchased"]["inferred_type"] == "binary"
    assert report["missing"]["missing_cells"] == 0
    assert report["duplicates"]["duplicate_rows"] == 0
    assert any(w["column"] == "email" for w in report["pii_warnings"])

    # Trigger second profiling run (history preserved, not overwritten)
    prof_res_2 = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/profile"
    )
    assert prof_res_2.status_code == 201
    run_id_2 = prof_res_2.json()["id"]
    assert run_id_2 != run_id_1

    runs_list = isolated_env.get(
        f"/api/v1/datasets/{dataset_id}/versions/1/profiles"
    )
    assert runs_list.status_code == 200
    assert len(runs_list.json()) == 2

    run_detail = isolated_env.get(f"/api/v1/profiling-runs/{run_id_1}")
    assert run_detail.status_code == 200
    assert run_detail.json()["id"] == run_id_1
    assert run_detail.json()["report"]["dimensions"]["row_count"] == 5


def test_profile_missing_dataset_version_returns_404(isolated_env):
    res = isolated_env.post(
        f"/api/v1/datasets/{uuid.uuid4()}/versions/1/profile"
    )
    assert res.status_code == 404
