import io
import uuid

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import Dataset, DatasetVersion, Organization, OrganizationMember, Project, User
from app.services.dataset import manager as dataset_manager
from app.services.dataset.service import sanitize_filename
from app.storage.local import LocalStorage
from tests.auth_helpers import authenticate_test_client


def test_sanitize_filename_edge_cases():
    assert sanitize_filename("../../evil.csv", expected_format="csv") == "evil.csv"
    assert sanitize_filename(r"C:\fakepath\dataset.csv", expected_format="csv") == "dataset.csv"
    assert (
        sanitize_filename('bad"\x00\r\n;name.csv', expected_format="csv")
        == "badname.csv"
    )
    assert sanitize_filename("", expected_format="csv") == "dataset.csv"
    assert sanitize_filename(".", expected_format="csv") == "dataset.csv"
    assert sanitize_filename("..", expected_format="csv") == "dataset.csv"
    assert sanitize_filename("...csv", expected_format="csv") == "dataset.csv"

    # Preserve validated extension regardless of client-provided extension
    assert sanitize_filename("report.exe", expected_format="parquet") == "report.parquet"

    # Max length 255 including extension
    long_name = ("a" * 300) + ".parquet"
    res = sanitize_filename(long_name, expected_format="parquet")
    assert len(res) == 255
    assert res.endswith(".parquet")


def test_data001_upload_and_download_filename_sanitization(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)

    suffix = uuid.uuid4().hex[:8]
    client = TestClient(app)
    uid = authenticate_test_client(client, f"fn_{suffix}@synthforge.dev", "FN Tester")

    with SessionLocal() as db:
        org = Organization(name=f"FNOrg {suffix}", created_by_user_id=uid)
        db.add(org)
        db.flush()
        db.add(OrganizationMember(organization_id=org.id, user_id=uid, role="owner"))
        proj = Project(organization_id=org.id, name=f"FNProj {suffix}")
        db.add(proj)
        db.commit()
        proj_id = proj.id

    csv_bytes = b"age,income\n30,50000\n40,60000\n"

    # 1. Upload with traversal + quotes + control chars in filename
    r_up = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ('../../"evil\r\nname.csv', io.BytesIO(csv_bytes), "text/csv")},
    )
    assert r_up.status_code == 201, r_up.text
    ds_data = r_up.json()
    ds_id = uuid.UUID(ds_data["id"])
    assert ds_data["original_filename"].endswith(".csv")
    assert ".." not in ds_data["original_filename"]
    assert '"' not in ds_data["original_filename"]
    assert "\r" not in ds_data["original_filename"]
    assert "\n" not in ds_data["original_filename"]
    with SessionLocal() as db:
        ds_row = db.get(Dataset, ds_id)
        assert ds_row is not None
        assert ds_row.storage_key.startswith("datasets/")
        assert "evil" not in ds_row.storage_key

    # 2. Download checks sanitized Content-Disposition header
    r_dl = client.get(f"/api/v1/datasets/{ds_id}/versions/1/download")
    assert r_dl.status_code == 200
    cd = r_dl.headers.get("content-disposition", "")
    assert "evil" in cd
    assert ".." not in cd
    assert "\r" not in cd
    assert "\n" not in cd

    # 2b. Even if a legacy DB row has an unsanitized original_filename, download sanitizes it
    with SessionLocal() as db:
        v1_row = db.scalar(
            db.query(DatasetVersion).filter(
                DatasetVersion.dataset_id == ds_id,
                DatasetVersion.version_number == 1,
            ).statement
        )
        v1_row.original_filename = '../../"legacy\r\nfile.csv'
        db.commit()
    r_dl_legacy = client.get(f"/api/v1/datasets/{ds_id}/versions/1/download")
    assert r_dl_legacy.status_code == 200
    cd_legacy = r_dl_legacy.headers.get("content-disposition", "")
    assert "legacyfile.csv" in cd_legacy
    assert ".." not in cd_legacy
    assert "\r" not in cd_legacy
    assert "\n" not in cd_legacy

    # 3. Upload v2 with Windows path + Parquet format
    pq_buf = io.BytesIO()
    pd.DataFrame({"a": [1, 2], "b": [3, 4]}).to_parquet(pq_buf, index=False)
    pq_buf.seek(0)
    r_v2 = client.post(
        f"/api/v1/datasets/{ds_id}/versions",
        files={"file": (r"C:\fakepath\clean_v2.parquet", pq_buf, "application/octet-stream")},
    )
    assert r_v2.status_code == 201, r_v2.text
    v2_data = r_v2.json()
    assert v2_data["original_filename"] == "clean_v2.parquet"
    with SessionLocal() as db:
        v2_row = db.get(DatasetVersion, uuid.UUID(v2_data["id"]))
        assert v2_row is not None
        assert v2_row.storage_key.startswith("datasets/")
        assert "fakepath" not in v2_row.storage_key

    r_dl2 = client.get(f"/api/v1/datasets/{ds_id}/versions/2/download")
    assert r_dl2.status_code == 200
    assert "clean_v2.parquet" in r_dl2.headers.get("content-disposition", "")

    # 4. Empty / dot filename rejected
    r_dot = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("..", io.BytesIO(csv_bytes), "text/csv")},
    )
    assert r_dot.status_code == 400
