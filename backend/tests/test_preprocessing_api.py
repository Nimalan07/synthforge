import io
import uuid

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import Organization, User
from app.services import preprocessing_service
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(preprocessing_service, "storage", temp_storage)
    return TestClient(app)


@pytest.fixture()
def project_id(isolated_env):
    suffix = uuid.uuid4().hex[:8]
    r_user = isolated_env.post(
        "/api/v1/users/",
        json={
            "email": f"prep_{suffix}@synthforge.dev",
            "display_name": "Prep Tester",
        },
    )
    assert r_user.status_code == 201
    user_id = uuid.UUID(r_user.json()["id"])

    r_org = isolated_env.post(
        "/api/v1/organizations/",
        json={
            "name": f"Prep Org {suffix}",
            "owner_user_id": str(user_id),
        },
    )
    assert r_org.status_code == 201
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = isolated_env.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"Prep Project {suffix}"},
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


def test_preprocess_csv_and_download_parquet(isolated_env, project_id):
    csv_bytes = (
        b"customer_id,age,income,gender\n"
        b"1,22,25000,Male\n"
        b"2,,55000,Female\n"
        b"2,,55000,Female\n"
        b"3,30,40000,Male\n"
    )
    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("raw.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201
    dataset_id = up.json()["id"]

    res = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/preprocess",
        json={
            "missing_values": {"strategy": "median"},
            "duplicates": {"remove_duplicates": True},
            "encoding": {"strategy": "label", "columns": ["gender"]},
            "scaling": {"strategy": "minmax", "columns": ["age", "income"]},
            "output_format": "parquet",
        },
    )
    assert res.status_code == 201
    run = res.json()
    run_id = run["id"]
    assert run["status"] == "succeeded"
    assert run["row_count"] == 3
    assert run["output_format"] == "parquet"
    assert run["report"]["steps"]["duplicates"]["rows_removed"] == 1

    # List runs & get detail
    runs_list = isolated_env.get(
        f"/api/v1/datasets/{dataset_id}/versions/1/preprocessing-runs"
    )
    assert runs_list.status_code == 200
    assert len(runs_list.json()) == 1

    detail = isolated_env.get(f"/api/v1/preprocessing-runs/{run_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == run_id

    # Download processed parquet and verify contents
    dl = isolated_env.get(f"/api/v1/preprocessing-runs/{run_id}/download")
    assert dl.status_code == 200
    processed_df = pd.read_parquet(io.BytesIO(dl.content))
    assert len(processed_df) == 3
    assert "customer_id" in processed_df.columns

    # Original v1 dataset remains untouched (4 rows)
    orig_dl = isolated_env.get(f"/api/v1/datasets/{dataset_id}/versions/1/download")
    assert orig_dl.status_code == 200
    assert orig_dl.content == csv_bytes


def test_preprocess_parquet_to_csv(isolated_env, project_id):
    df = pd.DataFrame({"x": [1.0, None, 3.0], "cat": ["a", "b", "a"]})
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)

    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("raw.parquet", buf.getvalue(), "application/octet-stream")},
    )
    assert up.status_code == 201
    dataset_id = up.json()["id"]

    res = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/preprocess",
        json={
            "missing_values": {"strategy": "mean"},
            "encoding": {"strategy": "onehot", "columns": ["cat"]},
            "output_format": "csv",
        },
    )
    assert res.status_code == 201
    run_id = res.json()["id"]
    assert res.json()["output_format"] == "csv"

    dl = isolated_env.get(f"/api/v1/preprocessing-runs/{run_id}/download")
    assert dl.status_code == 200
    out_df = pd.read_csv(io.BytesIO(dl.content))
    assert len(out_df) == 3
    assert "cat_a" in out_df.columns and "cat_b" in out_df.columns


def test_preprocess_missing_version_returns_404(isolated_env):
    res = isolated_env.post(
        f"/api/v1/datasets/{uuid.uuid4()}/versions/1/preprocess",
        json={},
    )
    assert res.status_code == 404
