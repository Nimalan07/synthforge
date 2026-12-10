import io
import uuid

import pandas as pd
from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import Organization, OrganizationMember, Project
from app.services import dp_synthesis_service, synthesis_service
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage
from tests.auth_helpers import authenticate_test_client


def _setup_project(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(synthesis_service, "storage", temp_storage)
    monkeypatch.setattr(dp_synthesis_service, "storage", temp_storage)

    suffix = uuid.uuid4().hex[:8]
    client = TestClient(app)
    uid = authenticate_test_client(client, f"b32b_{suffix}@synthforge.dev", "B32B Tester")
    with SessionLocal() as db:
        org = Organization(name=f"B32BOrg {suffix}", created_by_user_id=uid)
        db.add(org)
        db.flush()
        db.add(OrganizationMember(organization_id=org.id, user_id=uid, role="owner"))
        proj = Project(organization_id=org.id, name=f"B32BProj {suffix}")
        db.add(proj)
        db.commit()
        proj_id = proj.id
    return client, proj_id


def test_data003_and_data005_upload_limits_content_and_safe_errors(tmp_path, monkeypatch):
    client, proj_id = _setup_project(tmp_path, monkeypatch)

    # 1. Valid multilingual UTF-8 CSV succeeds
    utf8_csv = "name,city,score\nJosé,São Paulo,10\n李明,北京,20\nMüller,München,30\n".encode(
        "utf-8"
    )
    r_utf8 = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("utf8_ok.csv", io.BytesIO(utf8_csv), "text/csv")},
    )
    assert r_utf8.status_code == 201, r_utf8.text
    ds_id = r_utf8.json()["id"]

    # 2. NUL-byte CSV rejected
    r_nul = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("nul.csv", io.BytesIO(b"a,b\n1,\x002\n"), "text/csv")},
    )
    assert r_nul.status_code == 422

    # 3. Binary disguised as CSV (invalid UTF-8) rejected
    r_bin = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={
            "file": (
                "binary.csv",
                io.BytesIO(b"\xff\xfe\x80\x81\x90\x91"),
                "text/csv",
            )
        },
    )
    assert r_bin.status_code == 422

    # 4. Inconsistent CSV rows rejected with safe error (no temp path leak)
    bad_csv = b'a,b\n1,2\n3,4,5,6\n"unclosed'
    r_bad_csv = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("malformed.csv", io.BytesIO(bad_csv), "text/csv")},
    )
    assert r_bad_csv.status_code == 422
    detail_csv = r_bad_csv.json()["detail"].lower()
    assert "appdata" not in detail_csv
    assert "temp" not in detail_csv
    assert ".csv" not in detail_csv or "invalid csv" in detail_csv

    # 5. Malformed Parquet rejected with safe error (no temp path leak)
    r_bad_pq = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={
            "file": (
                "corrupt.parquet",
                io.BytesIO(b"PAR1corrupt_bodyPAR1"),
                "application/octet-stream",
            )
        },
    )
    assert r_bad_pq.status_code == 422
    detail_pq = r_bad_pq.json()["detail"].lower()
    assert "appdata" not in detail_pq
    assert "temp" not in detail_pq

    # 6. Row and column limits enforced on upload
    monkeypatch.setattr(settings, "MAX_DATASET_ROWS", 2)
    r_too_many_rows = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("rows.csv", io.BytesIO(b"a,b\n1,2\n3,4\n5,6\n"), "text/csv")},
    )
    assert r_too_many_rows.status_code == 413

    monkeypatch.setattr(settings, "MAX_DATASET_ROWS", 1000)
    monkeypatch.setattr(settings, "MAX_DATASET_COLUMNS", 2)
    r_too_many_cols = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("cols.csv", io.BytesIO(b"a,b,c\n1,2,3\n"), "text/csv")},
    )
    assert r_too_many_cols.status_code == 422

    # 7. Parquet uncompressed size limit enforced before materialization
    monkeypatch.setattr(settings, "MAX_DATASET_COLUMNS", 500)
    monkeypatch.setattr(settings, "MAX_PARQUET_UNCOMPRESSED_MB", 0)
    pq_buf = io.BytesIO()
    pd.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]}).to_parquet(pq_buf, index=False)
    pq_buf.seek(0)
    r_pq_bomb = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("bomb.parquet", pq_buf, "application/octet-stream")},
    )
    assert r_pq_bomb.status_code == 413

    assert ds_id is not None

    # 8. Total cell-count limit (MAX_DATASET_CELLS) enforced on CSV upload (below/at/above)
    monkeypatch.setattr(settings, "MAX_PARQUET_UNCOMPRESSED_MB", 512)
    monkeypatch.setattr(settings, "MAX_DATASET_CELLS", 6)
    r_cells_at = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("cells_at.csv", io.BytesIO(b"a,b\n1,2\n3,4\n5,6\n"), "text/csv")},
    )
    assert r_cells_at.status_code == 201
    r_cells_over = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("cells_over.csv", io.BytesIO(b"a,b\n1,2\n3,4\n5,6\n7,8\n"), "text/csv")},
    )
    assert r_cells_over.status_code == 413

    # 9. CSV field-size limit enforced without exposing temp path
    monkeypatch.setattr(settings, "MAX_DATASET_CELLS", 25_000_000)
    monkeypatch.setattr(settings, "MAX_CSV_FIELD_SIZE_BYTES", 16)
    r_field_ok = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("field_ok.csv", io.BytesIO(b"a,b\n" + (b"x" * 16) + b",1\n"), "text/csv")},
    )
    assert r_field_ok.status_code == 201
    r_field_over = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("field_over.csv", io.BytesIO(b"a,b\n" + (b"x" * 17) + b",1\n"), "text/csv")},
    )
    assert r_field_over.status_code == 422
    assert "appdata" not in r_field_over.json()["detail"].lower()
    assert "temp" not in r_field_over.json()["detail"].lower()


def test_dp_high_epsilon_warning_and_env_config_consistency(tmp_path, monkeypatch):
    from app.core.config import Settings
    from app.models import DPSynthesisRun, Dataset, DatasetVersion
    from app.services.dp_synthesis_service import compute_dataset_version_dp_budget
    from synthforge_engine.ingestion.loader import load_dataset

    # 1. Shared env var configures both Settings and ml_engine load_dataset consistently
    monkeypatch.setenv("MAX_DATASET_CELLS", "4")
    s = Settings()
    assert s.MAX_DATASET_CELLS == 4
    csv_path = tmp_path / "env_sync.csv"
    csv_path.write_text("a,b\n1,2\n3,4\n5,6\n", encoding="utf-8")
    try:
        load_dataset(csv_path, file_format="csv")
        assert False, "Expected ValueError for exceeding MAX_DATASET_CELLS=4"
    except ValueError as exc:
        assert "total cell count" in str(exc)

    # 2. High-epsilon warning appears when cumulative/pending epsilon > 10, absent when <= 10
    client, proj_id = _setup_project(tmp_path, monkeypatch)
    r_up = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("dp_warn.csv", io.BytesIO(b"a,b\n1,2\n3,4\n"), "text/csv")},
    )
    assert r_up.status_code == 201
    ds_id = uuid.UUID(r_up.json()["id"])

    with SessionLocal() as db:
        ver = db.query(DatasetVersion).filter(DatasetVersion.dataset_id == ds_id).one()
        low_run = DPSynthesisRun(
            dataset_version_id=ver.id,
            algorithm="dp_vae",
            status="running",
            dp_status="experimental",
            configuration={},
            requested_epsilon=5.0,
            delta=1e-5,
            max_grad_norm=1.0,
            requested_rows=10,
        )
        db.add(low_run)
        db.commit()
        budget_low = compute_dataset_version_dp_budget(ds_id, ver, db)
        assert not any("High " in w for w in budget_low.warnings)

        high_run = DPSynthesisRun(
            dataset_version_id=ver.id,
            algorithm="dp_vae",
            status="running",
            dp_status="experimental",
            configuration={},
            requested_epsilon=15.0,
            delta=1e-5,
            max_grad_norm=1.0,
            requested_rows=10,
        )
        db.add(high_run)
        db.commit()
        budget_high = compute_dataset_version_dp_budget(ds_id, ver, db)
        assert any("High pending privacy reservation" in w for w in budget_high.warnings)

        # Clean up running test rows so global stale-reservation recovery tests stay isolated
        db.delete(low_run)
        db.delete(high_run)
        db.commit()


def test_data004_api_rejects_excessive_synthesis_and_dp_hyperparameters(
    tmp_path, monkeypatch
):
    client, proj_id = _setup_project(tmp_path, monkeypatch)

    csv_bytes = b"age,income\n25,50000\n35,65000\n45,80000\n55,95000\n"
    r_up = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("bounds.csv", io.BytesIO(csv_bytes), "text/csv")},
    )
    assert r_up.status_code == 201
    ds_id = r_up.json()["id"]

    # Excessive CTGAN batch_size rejected before worker execution (422)
    r_syn_bad = client.post(
        f"/api/v1/datasets/{ds_id}/versions/1/synthesize",
        json={
            "algorithm": "ctgan",
            "num_rows": 10,
            "parameters": {"batch_size": 10000, "epochs": 5},
        },
    )
    assert r_syn_bad.status_code == 422

    # Excessive DP hyperparameters rejected by API schema (422)
    for bad_dp in [
        {"num_rows": 10, "target_epsilon": 500.0},
        {"num_rows": 10, "latent_dim": 1000},
        {"num_rows": 10, "batch_size": 10000},
        {"num_rows": 10, "learning_rate": 5.0},
        {"num_rows": 10, "max_grad_norm": 500.0},
    ]:
        r_dp = client.post(
            f"/api/v1/datasets/{ds_id}/versions/1/synthesize-dp",
            json=bad_dp,
        )
        assert r_dp.status_code == 422
