import io
import uuid

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import Organization, SynthesisRun, User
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
            "email": f"syn_{suffix}@synthforge.dev",
            "display_name": "Synthesis Tester",
        },
    )
    assert r_user.status_code == 201
    user_id = uuid.UUID(r_user.json()["id"])

    r_org = isolated_env.post(
        "/api/v1/organizations/",
        json={
            "name": f"Syn Org {suffix}",
            "owner_user_id": str(user_id),
        },
    )
    assert r_org.status_code == 201
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = isolated_env.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"Syn Project {suffix}"},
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


def test_list_available_algorithms(isolated_env):
    res = isolated_env.get("/api/v1/synthesis/algorithms")
    assert res.status_code == 200
    algos = {a["name"]: a for a in res.json()}
    assert algos["gaussian_copula"]["status"] == "available"
    assert algos["ctgan"]["status"] == "available"
    assert algos["tvae"]["status"] == "available"


def test_gaussian_copula_synthesis_workflow_and_immutability(
    isolated_env, project_id
):
    csv_bytes = (
        b"customer_id,age,salary,department\n"
        b"1,22,25000,IT\n"
        b"2,25,35000,HR\n"
        b"3,29,50000,IT\n"
        b"4,35,70000,Finance\n"
        b"5,42,90000,HR\n"
    )
    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("employees.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201
    dataset_id = up.json()["id"]

    syn_res = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
        json={
            "algorithm": "gaussian_copula",
            "num_rows": 50,
            "random_seed": 42,
            "parameters": {
                "exclude_identifiers": True,
                "preserve_missingness": True,
            },
        },
    )
    assert syn_res.status_code == 201
    run = syn_res.json()
    run_id = run["id"]
    assert run["algorithm"] == "gaussian_copula"
    assert run["status"] == "succeeded"
    assert run["requested_rows"] == 50
    assert run["generated_rows"] == 50
    assert run["artifact_format"] == "parquet"
    assert "not differentially private" in run["privacy_notice"].lower()

    # Retrieve run detail & list previous runs
    detail = isolated_env.get(f"/api/v1/synthesis-runs/{run_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == run_id

    history = isolated_env.get(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesis-runs"
    )
    assert history.status_code == 200
    assert len(history.json()) == 1

    # Download generated Parquet
    dl = isolated_env.get(f"/api/v1/synthesis-runs/{run_id}/download")
    assert dl.status_code == 200
    syn_df = pd.read_parquet(io.BytesIO(dl.content))
    assert len(syn_df) == 50
    assert "age" in syn_df.columns
    assert "customer_id" not in syn_df.columns

    # Verify original dataset v1 remains completely unchanged
    orig_dl = isolated_env.get(
        f"/api/v1/datasets/{dataset_id}/versions/1/download"
    )
    assert orig_dl.status_code == 200
    assert orig_dl.content == csv_bytes


def test_reject_invalid_synthesis_requests(isolated_env, project_id):
    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("small.csv", b"age\n20\n30\n", "text/csv")},
    )
    dataset_id = up.json()["id"]

    # Unsupported algorithm
    bad_algo = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
        json={"algorithm": "unknown_algo", "num_rows": 10},
    )
    assert bad_algo.status_code == 422

    # Invalid row count
    bad_rows = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
        json={"algorithm": "gaussian_copula", "num_rows": 0},
    )
    assert bad_rows.status_code == 422

    # Missing dataset version
    missing_ver = isolated_env.post(
        f"/api/v1/datasets/{uuid.uuid4()}/versions/1/synthesize",
        json={"algorithm": "gaussian_copula", "num_rows": 10},
    )
    assert missing_ver.status_code == 404


def test_failed_generation_records_failure_and_blocks_download(
    isolated_env, project_id
):
    # Dataset with only an identifier column -> excluded -> synthesis fails cleanly
    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("ids.csv", b"customer_id\n1\n2\n3\n", "text/csv")},
    )
    dataset_id = up.json()["id"]

    res = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
        json={"algorithm": "gaussian_copula", "num_rows": 10},
    )
    assert res.status_code == 422

    runs = isolated_env.get(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesis-runs"
    ).json()
    assert len(runs) == 1
    assert runs[0]["status"] == "failed"
    assert runs[0]["error_message"] is not None

    dl = isolated_env.get(f"/api/v1/synthesis-runs/{runs[0]['id']}/download")
    assert dl.status_code == 404


def test_ctgan_synthesis_download_and_evaluation(isolated_env, project_id):
    rows = [
        f"{i},{22 + (i % 35)},{30000 + (i % 10) * 5000},{'IT' if i % 2 == 0 else 'HR'}"
        for i in range(1, 26)
    ]
    csv_bytes = ("customer_id,age,salary,department\n" + "\n".join(rows) + "\n").encode(
        "utf-8"
    )
    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("ctgan_emp.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201
    dataset_id = up.json()["id"]

    syn_res = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
        json={
            "algorithm": "ctgan",
            "num_rows": 20,
            "random_seed": 42,
            "parameters": {
                "epochs": 2,
                "batch_size": 20,
                "pac": 10,
                "enable_gpu": False,
                "exclude_identifiers": True,
                "preserve_missingness": True,
            },
        },
    )
    assert syn_res.status_code == 201
    run = syn_res.json()
    run_id = run["id"]
    assert run["algorithm"] == "ctgan"
    assert run["status"] == "succeeded"
    assert run["generated_rows"] == 20
    assert "not provide differential privacy" in run["privacy_notice"].lower()

    dl = isolated_env.get(f"/api/v1/synthesis-runs/{run_id}/download")
    assert dl.status_code == 200
    syn_df = pd.read_parquet(io.BytesIO(dl.content))
    assert len(syn_df) == 20
    assert "customer_id" not in syn_df.columns

    ev = isolated_env.post(f"/api/v1/synthesis-runs/{run_id}/evaluate")
    assert ev.status_code == 201
    assert ev.json()["status"] == "succeeded"
    assert 0.0 <= ev.json()["overall_score"] <= 100.0


def test_tvae_synthesis_download_and_evaluation(isolated_env, project_id):
    rows = [
        f"{i},{22 + (i % 35)},{30000 + (i % 10) * 5000},{'IT' if i % 2 == 0 else 'HR'}"
        for i in range(1, 26)
    ]
    csv_bytes = ("customer_id,age,salary,department\n" + "\n".join(rows) + "\n").encode(
        "utf-8"
    )
    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("tvae_emp.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201
    dataset_id = up.json()["id"]

    syn_res = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
        json={
            "algorithm": "tvae",
            "num_rows": 20,
            "random_seed": 42,
            "parameters": {
                "epochs": 2,
                "batch_size": 20,
                "loss_factor": 2,
                "enable_gpu": False,
                "exclude_identifiers": True,
                "preserve_missingness": True,
            },
        },
    )
    assert syn_res.status_code == 201
    run = syn_res.json()
    run_id = run["id"]
    assert run["algorithm"] == "tvae"
    assert run["status"] == "succeeded"
    assert run["generated_rows"] == 20
    assert "not provide differential privacy" in run["privacy_notice"].lower()

    dl = isolated_env.get(f"/api/v1/synthesis-runs/{run_id}/download")
    assert dl.status_code == 200
    syn_df = pd.read_parquet(io.BytesIO(dl.content))
    assert len(syn_df) == 20
    assert "customer_id" not in syn_df.columns

    ev = isolated_env.post(f"/api/v1/synthesis-runs/{run_id}/evaluate")
    assert ev.status_code == 201
    assert ev.json()["status"] == "succeeded"
    assert 0.0 <= ev.json()["overall_score"] <= 100.0
