import io
import uuid

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import Organization, Project, User
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage


@pytest.fixture()
def isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    return temp_storage


@pytest.fixture()
def client(isolated_storage):
    return TestClient(app)


@pytest.fixture()
def project(client):
    suffix = uuid.uuid4().hex[:8]
    user_id = None
    org_id = None

    r_user = client.post(
        "/api/v1/users/",
        json={
            "email": f"ds_{suffix}@synthforge.dev",
            "display_name": "Dataset Tester",
        },
    )
    assert r_user.status_code == 201
    user_id = uuid.UUID(r_user.json()["id"])

    r_org = client.post(
        "/api/v1/organizations/",
        json={
            "name": f"Dataset Org {suffix}",
            "owner_user_id": str(user_id),
        },
    )
    assert r_org.status_code == 201
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = client.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"Dataset Project {suffix}"},
    )
    assert r_proj.status_code == 201
    proj_data = r_proj.json()

    class _Proj:
        id = proj_data["id"]

    yield _Proj()

    with SessionLocal() as db:
        org = db.get(Organization, org_id)
        if org is not None:
            db.delete(org)
        user = db.get(User, user_id)
        if user is not None:
            db.delete(user)
        db.commit()


def test_upload_csv(client, project):
    response = client.post(
        f"/api/v1/projects/{project.id}/datasets",
        files={
            "file": (
                "customers.csv",
                b"id,age\n1,22\n2,35\n",
                "text/csv",
            )
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["row_count"] == 2
    assert data["column_count"] == 2
    assert data["file_format"] == "csv"


def test_upload_parquet(client, project):
    df = pd.DataFrame({"id": [1, 2, 3], "age": [22, 35, 40]})
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    buf.seek(0)

    response = client.post(
        f"/api/v1/projects/{project.id}/datasets",
        files={
            "file": (
                "customers.parquet",
                buf.getvalue(),
                "application/octet-stream",
            )
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["row_count"] == 3
    assert data["column_count"] == 2
    assert data["file_format"] == "parquet"


def test_reject_unsupported_file(client, project):
    response = client.post(
        f"/api/v1/projects/{project.id}/datasets",
        files={
            "file": (
                "customers.txt",
                b"some data",
                "text/plain",
            )
        },
    )
    assert response.status_code == 415


def test_reject_empty_file(client, project):
    response = client.post(
        f"/api/v1/projects/{project.id}/datasets",
        files={
            "file": (
                "empty.csv",
                b"",
                "text/csv",
            )
        },
    )
    assert response.status_code == 400


def test_reject_oversized_file(client, project, monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 0)
    response = client.post(
        f"/api/v1/projects/{project.id}/datasets",
        files={
            "file": (
                "big.csv",
                b"id,age\n1,22\n",
                "text/csv",
            )
        },
    )
    assert response.status_code == 413


def test_reject_malformed_csv_and_invalid_parquet(client, project):
    bad_csv = client.post(
        f"/api/v1/projects/{project.id}/datasets",
        files={
            "file": (
                "bad.csv",
                b"\xff\xfe\x00\x00",
                "text/csv",
            )
        },
    )
    assert bad_csv.status_code == 422

    bad_parquet = client.post(
        f"/api/v1/projects/{project.id}/datasets",
        files={
            "file": (
                "bad.parquet",
                b"NOT_A_PARQUET_FILE",
                "application/octet-stream",
            )
        },
    )
    assert bad_parquet.status_code == 422


def test_missing_project_and_dataset(client):
    r_proj = client.post(
        f"/api/v1/projects/{uuid.uuid4()}/datasets",
        files={"file": ("c.csv", b"id\n1\n", "text/csv")},
    )
    assert r_proj.status_code == 404

    r_ds = client.post(
        f"/api/v1/datasets/{uuid.uuid4()}/versions",
        files={"file": ("c.csv", b"id\n1\n", "text/csv")},
    )
    assert r_ds.status_code == 404


def test_create_second_version_and_preserve_download(client, project):
    v1_bytes = b"id,age\n1,22\n2,35\n"
    v2_bytes = b"id,age\n1,22\n2,35\n3,40\n"

    first = client.post(
        f"/api/v1/projects/{project.id}/datasets",
        files={"file": ("customers.csv", v1_bytes, "text/csv")},
    )
    assert first.status_code == 201
    dataset_id = first.json()["id"]

    second = client.post(
        f"/api/v1/datasets/{dataset_id}/versions",
        files={"file": ("customers_v2.csv", v2_bytes, "text/csv")},
    )
    assert second.status_code == 201
    assert second.json()["version_number"] == 2
    assert second.json()["row_count"] == 3

    history = client.get(f"/api/v1/datasets/{dataset_id}/versions")
    assert history.status_code == 200
    versions = history.json()
    assert len(versions) == 2
    assert versions[0]["sha256_hash"] != versions[1]["sha256_hash"]

    # List and detail endpoints
    listing = client.get(f"/api/v1/projects/{project.id}/datasets")
    assert listing.status_code == 200
    assert len(listing.json()) == 1

    detail = client.get(f"/api/v1/datasets/{dataset_id}")
    assert detail.status_code == 200
    assert detail.json()["row_count"] == 3

    # Download version 1 and verify original contents are preserved
    dl_v1 = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/download")
    assert dl_v1.status_code == 200
    assert dl_v1.content == v1_bytes
