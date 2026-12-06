import uuid

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import Organization, User
from app.services import synthesis_service, utility_service
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage
from tests.auth_helpers import authenticate_test_client


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(synthesis_service, "storage", temp_storage)
    monkeypatch.setattr(utility_service, "storage", temp_storage)
    return TestClient(app)


@pytest.fixture()
def project_id(isolated_env):
    suffix = uuid.uuid4().hex[:8]
    user_id = authenticate_test_client(
        isolated_env,
        f"util_{suffix}@synthforge.dev",
        "Utility Tester",
    )

    r_org = isolated_env.post(
        "/api/v1/organizations/",
        json={
            "name": f"Utility Org {suffix}",
            "owner_user_id": str(user_id),
        },
    )
    assert r_org.status_code == 201
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = isolated_env.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"Utility Project {suffix}"},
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


def test_utility_evaluation_workflow_and_validation(isolated_env, project_id):
    rows = []
    for i in range(1, 51):
        age = 22 + (i % 40)
        salary = age * 1500 + (i % 5) * 1000
        purchased = 1 if age > 40 else 0
        dept = "IT" if i % 2 == 0 else "HR"
        rows.append(f"{i},{age},{salary},{dept},{purchased}")

    csv_bytes = (
        "customer_id,age,salary,department,purchased\n" + "\n".join(rows) + "\n"
    ).encode("utf-8")

    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("utility.csv", csv_bytes, "text/csv")},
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

    util_res = isolated_env.post(
        f"/api/v1/synthesis-runs/{syn_run_id}/evaluate-utility",
        json={
            "target_column": "purchased",
            "task_type": "auto",
            "model_family": "random_forest",
            "random_seed": 42,
        },
    )
    assert util_res.status_code == 201
    data = util_res.json()
    util_id = data["id"]

    assert data["status"] == "succeeded"
    assert data["task_type"] == "classification"
    assert 0.0 <= data["utility_score"] <= 100.0
    assert data["results"]["trtr"]["accuracy"] is not None
    assert data["results"]["tstr"]["f1"] is not None
    assert "does not establish privacy" in data["privacy_notice"].lower()

    detail = isolated_env.get(f"/api/v1/utility-runs/{util_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == util_id

    listing = isolated_env.get(
        f"/api/v1/synthesis-runs/{syn_run_id}/utility-evaluations"
    )
    assert listing.status_code == 200
    assert len(listing.json()) == 1

    # Missing target column -> 422
    bad_target = isolated_env.post(
        f"/api/v1/synthesis-runs/{syn_run_id}/evaluate-utility",
        json={"target_column": "nonexistent_col"},
    )
    assert bad_target.status_code == 422

    # Missing synthesis run -> 404
    missing_run = isolated_env.post(
        f"/api/v1/synthesis-runs/{uuid.uuid4()}/evaluate-utility",
        json={"target_column": "purchased"},
    )
    assert missing_run.status_code == 404

    # Unauthorized second user / organization -> 403
    other_client = TestClient(app)
    other_suffix = uuid.uuid4().hex[:8]
    other_user_id = authenticate_test_client(
        other_client,
        f"unauth_util_{other_suffix}@synthforge.dev",
        "Unauthorized Utility Tester",
    )
    try:
        forbidden_post = other_client.post(
            f"/api/v1/synthesis-runs/{syn_run_id}/evaluate-utility",
            json={"target_column": "purchased"},
        )
        assert forbidden_post.status_code == 403

        forbidden_get = other_client.get(f"/api/v1/utility-runs/{util_id}")
        assert forbidden_get.status_code == 403
    finally:
        with SessionLocal() as db:
            other_user = db.get(User, other_user_id)
            if other_user is not None:
                db.delete(other_user)
                db.commit()


def test_repeated_utility_api_routing_persistence_and_validation(
    isolated_env, project_id, monkeypatch
):
    rows = []
    for i in range(1, 31):
        age = 22 + (i % 30)
        purchased = 1 if age > 35 else 0
        rows.append(f"{i},{age},{purchased}")

    csv_bytes = ("customer_id,age,purchased\n" + "\n".join(rows) + "\n").encode("utf-8")
    up = isolated_env.post(
        f"/api/v1/projects/{project_id}/datasets",
        files={"file": ("rep_util.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201
    dataset_id = up.json()["id"]

    syn = isolated_env.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
        json={"algorithm": "gaussian_copula", "num_rows": 40, "random_seed": 42},
    )
    assert syn.status_code == 201
    syn_run_id = syn.json()["id"]

    # 1. Invalid repeated request parameters -> 422
    invalid_payloads = [
        {"target_column": "purchased", "n_splits": 0},
        {"target_column": "purchased", "n_splits": 31},
        {"target_column": "purchased", "n_splits": 1, "seeds": []},
        {"target_column": "purchased", "n_splits": 3, "seeds": [1, 2, 1]},
        {"target_column": "purchased", "n_splits": 3, "seeds": [1, 2]},
    ]
    for bad in invalid_payloads:
        r_bad = isolated_env.post(
            f"/api/v1/synthesis-runs/{syn_run_id}/evaluate-utility",
            json=bad,
        )
        assert r_bad.status_code == 422, f"Expected 422 for {bad}, got {r_bad.status_code}"

    # 2. Spy on v2 vs v3 routing
    calls: list[tuple[str, object]] = []

    def fake_v2(real_path, synthetic_path, config, real_format=None, synthetic_format=None):
        calls.append(("v2", config))
        return {
            "target_column": config.target_column,
            "task_type": "classification",
            "model_family": config.model_family,
            "feature_columns": ["age"],
            "real_train_rows": 24,
            "real_test_rows": 6,
            "synthetic_train_rows": 40,
            "primary_metric": "macro_f1",
            "tstr_to_trtr_ratio": 0.85,
            "utility_score": 85.0,
            "trtr": {"accuracy": 0.9, "f1": 0.9, "macro_f1": 0.9, "roc_auc": 0.92},
            "tstr": {"accuracy": 0.8, "f1": 0.8, "macro_f1": 0.765, "roc_auc": 0.84},
            "privacy_notice": "High downstream ML utility (TSTR) does not establish privacy protection.",
        }

    def fake_v3(real_path, synthetic_path, config, real_format=None, synthetic_format=None):
        calls.append(("v3", config))
        return {
            "target_column": config.target_column,
            "task_type": "classification",
            "model_family": config.model_family,
            "feature_columns": ["age"],
            "real_train_rows": 24,
            "real_test_rows": 6,
            "synthetic_train_rows": 40,
            "primary_metric": "macro_f1",
            "tstr_to_trtr_ratio": 0.88,
            "utility_score": 88.0,
            "trtr": {"accuracy": 0.9, "f1": 0.9, "macro_f1": 0.9, "roc_auc": 0.92},
            "tstr": {"accuracy": 0.82, "f1": 0.82, "macro_f1": 0.792, "roc_auc": 0.86},
            "privacy_notice": "High downstream ML utility (TSTR) does not establish privacy protection.",
            "repeated_evaluation": {
                "n_splits_requested": config.n_splits,
                "n_splits_succeeded": config.n_splits,
                "n_splits_failed": 0,
                "seeds_requested": config.resolve_seeds(),
                "seeds_succeeded": config.resolve_seeds(),
                "stability_label": "stable",
                "win_rate": 33.33,
                "near_parity_rate": 66.67,
                "utility_score_stats": {"mean": 88.0, "std": 3.5, "min": 84.5, "max": 91.5, "iqr": 3.5},
                "statistical_limitations": ["Repeated holdout splits are correlated."],
            },
        }

    monkeypatch.setattr(utility_service, "evaluate_utility_files", fake_v2)
    monkeypatch.setattr(utility_service, "evaluate_utility_repeated_files", fake_v3)

    # n_splits=1 without seeds -> must follow v2 path
    r_v2 = isolated_env.post(
        f"/api/v1/synthesis-runs/{syn_run_id}/evaluate-utility",
        json={"target_column": "purchased", "n_splits": 1},
    )
    assert r_v2.status_code == 201
    assert calls[-1][0] == "v2"
    assert r_v2.json()["utility_score"] == 85.0
    assert "repeated_evaluation" not in (r_v2.json()["results"] or {})

    # n_splits=3 with explicit seeds -> must follow v3 path and persist payload
    r_v3 = isolated_env.post(
        f"/api/v1/synthesis-runs/{syn_run_id}/evaluate-utility",
        json={"target_column": "purchased", "n_splits": 3, "seeds": [10, 20, 30]},
    )
    assert r_v3.status_code == 201
    assert calls[-1][0] == "v3"
    assert calls[-1][1].n_splits == 3
    assert calls[-1][1].seeds == [10, 20, 30]

    v3_data = r_v3.json()
    assert v3_data["utility_score"] == 88.0
    assert v3_data["tstr_to_trtr_ratio"] == 0.88
    assert v3_data["results"]["repeated_evaluation"]["n_splits_succeeded"] == 3
    assert v3_data["results"]["repeated_evaluation"]["statistical_limitations"]

    # GET endpoint returns persisted repeated payload
    r_get = isolated_env.get(f"/api/v1/utility-runs/{v3_data['id']}")
    assert r_get.status_code == 200
    assert r_get.json()["results"]["repeated_evaluation"]["seeds_succeeded"] == [10, 20, 30]
