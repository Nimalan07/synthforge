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
from synthforge_engine.differential_privacy.schemas import DPConfig
from synthforge_engine.differential_privacy.synthesizer import DPVAESynthesizer
from tests.auth_helpers import authenticate_test_client


@pytest.fixture()
def dp_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(dp_synthesis_service, "storage", temp_storage)
    client = TestClient(app)

    suffix = uuid.uuid4().hex[:8]
    user_id = authenticate_test_client(client, f"dpaudit_{suffix}@synthforge.dev", "DP Auditor")
    r_org = client.post("/api/v1/organizations/", json={"name": f"DP Audit Org {suffix}"})
    assert r_org.status_code == 201
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = client.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"DP Audit Proj {suffix}"},
    )
    assert r_proj.status_code == 201
    proj_id = r_proj.json()["id"]

    rows = [
        f"{i},{20 + (i % 40)},{30000 + (i % 10) * 5000},{'IT' if i % 2 == 0 else 'HR'}"
        for i in range(1, 31)
    ]
    csv_bytes = ("customer_id,age,income,dept\n" + "\n".join(rows) + "\n").encode("utf-8")
    up = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("dp_audit.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201
    yield client, up.json()["id"]

    with SessionLocal() as db:
        o = db.get(Organization, org_id)
        if o is not None:
            db.delete(o)
        u = db.get(User, user_id)
        if u is not None:
            db.delete(u)
        db.commit()


def test_dp_rejects_unsafe_delta_ge_1_over_n():
    df = pd.DataFrame({"age": [20, 30, 40, 50, 60, 25, 35, 45, 55, 65]})
    # N=10, so delta=0.1 >= 1/10 must be rejected
    cfg = DPConfig(num_rows=10, target_epsilon=5.0, delta=0.1, epochs=1, batch_size=5)
    with pytest.raises(ValueError, match="strictly less than 1/N"):
        DPVAESynthesizer(cfg).fit(df)


def test_dp_rejects_inverted_bounds_and_missing_categorical_vocab(dp_env):
    client, dataset_id = dp_env

    # Inverted bounds (low >= high) -> 422
    r_bad_bounds = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        json={
            "num_rows": 10,
            "target_epsilon": 5.0,
            "delta": 1e-5,
            "epochs": 1,
            "batch_size": 10,
            "numerical_bounds": {"age": [80, 18], "income": [10000, 100000]},
            "categorical_vocabularies": {"dept": ["IT", "HR"]},
        },
    )
    assert r_bad_bounds.status_code == 422

    # Missing categorical_vocabularies for 'dept' -> 422 (prevents private vocabulary leakage)
    r_missing_vocab = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        json={
            "num_rows": 10,
            "target_epsilon": 5.0,
            "delta": 1e-5,
            "epochs": 1,
            "batch_size": 10,
            "numerical_bounds": {"age": [18, 80], "income": [10000, 100000]},
        },
    )
    assert r_missing_vocab.status_code == 422


def test_dp_metadata_cannot_be_fabricated_via_api(dp_env):
    client, dataset_id = dp_env

    # Client tries to inject dp_status='dp_verified' and achieved_epsilon=0.001
    r = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        json={
            "num_rows": 10,
            "target_epsilon": 5.0,
            "delta": 1e-5,
            "epochs": 2,
            "batch_size": 15,
            "secure_mode": False,
            "dp_status": "dp_verified",
            "achieved_epsilon": 0.001,
            "numerical_bounds": {"age": [18, 80], "income": [10000, 150000]},
            "categorical_vocabularies": {"dept": ["IT", "HR"]},
        },
    )
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["dp_status"] == "experimental"
    assert data["achieved_epsilon"] > 0.01
    assert data["accountant_metadata"]["secure_rng"] is False
    assert data["accountant_metadata"]["adjacency"] == "add_remove_one"
