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
from app.services import dp_synthesis_service
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(dp_synthesis_service, "storage", temp_storage)
    return TestClient(app)


@pytest.fixture()
def project_id(isolated_env):
    suffix = uuid.uuid4().hex[:8]
    r_user = isolated_env.post(
        "/api/v1/users/",
        json={
            "email": f"dp_{suffix}@synthforge.dev",
            "display_name": "DP Tester",
        },
    )
    user_id = uuid.UUID(r_user.json()["id"])

    r_org = isolated_env.post(
        "/api/v1/organizations/",
        json={
            "name": f"DP Org {suffix}",
            "owner_user_id": str(user_id),
        },
    )
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = isolated_env.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"DP Project {suffix}"},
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


def test_dp_synthesis_workflow_and_validation(isolated_env, project_id):
    rows = [
        f"{i},{20 + (i % 40)},{30000 + (i % 10) * 5000},{'IT' if i % 2 == 0 else 'HR'}"
        for i in range(1, 31)
    ]
    csv_bytes = (
        "customer_id,age,income,dept\n" + "\n".join(rows) + "\n"
    ).encode("utf-8")

    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("dp_data.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201
    dataset_id = up.json()["id"]

    # Invalid epsilon -> 422
    bad_eps = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        json={"num_rows": 20, "target_epsilon": -1.0},
    )
    assert bad_eps.status_code == 422

    # Valid DP synthesis
    dp_res = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        json={
            "num_rows": 20,
            "target_epsilon": 5.0,
            "delta": 1e-5,
            "max_grad_norm": 1.0,
            "epochs": 3,
            "batch_size": 16,
            "numerical_bounds": {"age": [18, 80], "income": [10000, 150000]},
            "categorical_vocabularies": {"dept": ["IT", "HR"]},
            "output_format": "parquet",
        },
    )
    assert dp_res.status_code == 201
    run = dp_res.json()
    run_id = run["id"]

    assert run["status"] == "succeeded"
    assert run["dp_status"] == "experimental"
    assert run["achieved_epsilon"] <= 5.05
    assert run["noise_multiplier"] > 0
    assert run["training_steps"] > 0
    assert run["generated_rows"] == 20

    # List & get detail
    runs_list = isolated_env.get("/api/v1/dp-runs")
    assert runs_list.status_code == 200
    assert any(r["id"] == run_id for r in runs_list.json())

    detail = isolated_env.get(f"/api/v1/dp-runs/{run_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == run_id

    # Download parquet
    dl = isolated_env.get(f"/api/v1/dp-runs/{run_id}/download")
    assert dl.status_code == 200
    df_out = pd.read_parquet(io.BytesIO(dl.content))
    assert len(df_out) == 20
    assert "customer_id" not in df_out.columns
