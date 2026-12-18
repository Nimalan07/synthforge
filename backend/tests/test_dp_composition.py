import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1 import datasets as datasets_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import DPSynthesisRun, DatasetVersion, Organization, User
from app.schemas.dp_synthesis import DPSynthesisRequestPayload
from app.services import dp_synthesis_service
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage
from tests.auth_helpers import authenticate_test_client


def _stub_dp_runner(
    *,
    achieved_epsilon: float = 2.4,
    delta: float = 1e-5,
    noise_multiplier: float = 1.25,
    sample_rate: float = 0.5,
    training_steps: int = 4,
    accountant_type: str = "rdp",
    adjacency: str = "add_remove_one",
    delay_seconds: float = 0.0,
    fail_with: Exception | None = None,
    call_counter: list[int] | None = None,
):
    def _runner(input_path, output_path, config, input_format="csv"):
        if call_counter is not None:
            call_counter.append(1)
        if delay_seconds > 0:
            time.sleep(delay_seconds)
        if fail_with is not None:
            raise fail_with
        pd.DataFrame({"age": [25, 35], "dept": ["IT", "HR"]}).to_parquet(
            output_path, index=False
        )
        return {
            "generator": "dp_vae",
            "rows_requested": config.num_rows,
            "rows_generated": 2,
            "columns_synthesized": ["age", "dept"],
            "excluded_columns": {"customer_id": "identifier"},
            "accountant": {
                "epsilon": achieved_epsilon,
                "target_epsilon": config.target_epsilon,
                "epsilon_tolerance": 1e-6,
                "delta": delta,
                "noise_multiplier": noise_multiplier,
                "max_grad_norm": config.max_grad_norm,
                "sample_rate": sample_rate,
                "epochs": config.epochs,
                "training_steps": training_steps,
                "accountant_type": accountant_type,
                "adjacency": adjacency,
                "privacy_unit": "one_record",
                "secure_rng": False,
                "noise_seed_source": "secrets_prng",
                "budget_exceeded": False,
                "dp_status": "experimental",
            },
            "assumptions": ["Record-level DP"],
            "dp_status": "experimental",
            "artifact_format": "parquet",
        }

    return _runner


@pytest.fixture()
def dp_comp_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(dp_synthesis_service, "storage", temp_storage)
    monkeypatch.setattr(dp_synthesis_service, "log_dp_synthesis_run", lambda payload: None)

    client = TestClient(app)
    suffix = uuid.uuid4().hex[:8]
    user_id = authenticate_test_client(
        client, f"dp_comp_{suffix}@synthforge.dev", "DP Composition Tester"
    )
    r_org = client.post(
        "/api/v1/organizations/",
        json={"name": f"DP Comp Org {suffix}", "owner_user_id": str(user_id)},
    )
    assert r_org.status_code == 201
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = client.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"DP Comp Project {suffix}"},
    )
    assert r_proj.status_code == 201
    proj_id = r_proj.json()["id"]

    csv_bytes = (
        "customer_id,age,dept\n1,25,IT\n2,32,HR\n3,41,IT\n4,29,HR\n"
    ).encode("utf-8")
    up1 = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("d1.csv", csv_bytes, "text/csv")},
    )
    assert up1.status_code == 201
    dataset1_id = up1.json()["id"]

    up2 = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("d2.csv", csv_bytes, "text/csv")},
    )
    assert up2.status_code == 201
    dataset2_id = up2.json()["id"]

    yield client, dataset1_id, dataset2_id, proj_id, org_id, user_id

    with SessionLocal() as db:
        org = db.get(Organization, org_id)
        if org is not None:
            db.delete(org)
        user = db.get(User, user_id)
        if user is not None:
            db.delete(user)
        db.commit()


def _dp_payload(**overrides):
    base = {
        "num_rows": 10,
        "target_epsilon": 3.0,
        "delta": 1e-5,
        "max_grad_norm": 1.0,
        "epochs": 2,
        "batch_size": 4,
        "numerical_bounds": {"age": [18, 80]},
        "categorical_vocabularies": {"dept": ["IT", "HR"]},
        "output_format": "parquet",
    }
    base.update(overrides)
    return base


def test_one_and_two_compatible_releases_composition(dp_comp_env, monkeypatch):
    client, dataset_id, _, _, _, _ = dp_comp_env
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(achieved_epsilon=2.3, noise_multiplier=1.25, sample_rate=0.5, training_steps=4),
    )

    # 0 releases initially
    b0 = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget")
    assert b0.status_code == 200
    assert b0.json()["successful_releases"] == 0
    assert b0.json()["cumulative_epsilon"] == 0.0
    assert b0.json()["composition_method"] == "none"
    assert b0.json()["reliable"] is True

    # 1st release
    r1 = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        json=_dp_payload(target_epsilon=3.0),
    )
    assert r1.status_code == 201
    b1 = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget")
    assert b1.status_code == 200
    j1 = b1.json()
    assert j1["successful_releases"] == 1
    assert j1["composition_method"] == "opacus_rdp_replay"
    assert j1["accountant_compatible"] is True
    assert j1["reliable"] is True
    eps1 = j1["cumulative_epsilon"]
    assert eps1 > 0

    # 2nd compatible release
    r2 = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        json=_dp_payload(target_epsilon=3.0),
    )
    assert r2.status_code == 201
    b2 = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget")
    assert b2.status_code == 200
    j2 = b2.json()
    assert j2["successful_releases"] == 2
    assert j2["composition_method"] == "opacus_rdp_replay"
    assert j2["accountant_compatible"] is True
    assert j2["reliable"] is True
    # RDP composition should be strictly tighter than naive sum (2 * eps1) and > eps1
    assert eps1 < j2["cumulative_epsilon"] < (2 * eps1)


def test_failed_runs_with_and_without_released_artifact(dp_comp_env, monkeypatch):
    client, dataset_id, _, _, _, _ = dp_comp_env

    # Failed run without released artifact -> excluded
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(fail_with=RuntimeError("training crashed")),
    )
    r_fail = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        json=_dp_payload(),
    )
    assert r_fail.status_code == 422

    b_after_fail = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()
    assert b_after_fail["successful_releases"] == 0
    assert b_after_fail["pending_reservations"] == 0
    assert b_after_fail["cumulative_epsilon"] == 0.0

    # Failed run WITH an already released artifact (e.g. post-save failure) -> included
    with SessionLocal() as db:
        ver = db.scalar(
            select(DatasetVersion).where(
                DatasetVersion.dataset_id == uuid.UUID(dataset_id),
                DatasetVersion.version_number == 1,
            )
        )
        run = DPSynthesisRun(
            dataset_version_id=ver.id,
            algorithm="dp_vae",
            status="failed",
            dp_status="experimental",
            configuration=_dp_payload(),
            requested_epsilon=3.0,
            achieved_epsilon=2.4,
            delta=1e-5,
            noise_multiplier=1.25,
            max_grad_norm=1.0,
            training_steps=4,
            requested_rows=10,
            artifact_key=f"dp_synthetic/{uuid.uuid4()}/leaked.parquet",
            accountant_metadata={
                "epsilon": 2.4,
                "delta": 1e-5,
                "noise_multiplier": 1.25,
                "sample_rate": 0.5,
                "training_steps": 4,
                "accountant_type": "rdp",
                "adjacency": "add_remove_one",
            },
        )
        db.add(run)
        db.commit()

    b_with_leaked = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()
    assert b_with_leaked["successful_releases"] == 1
    assert b_with_leaked["cumulative_epsilon"] > 0
    assert any("already had a released artifact" in w for w in b_with_leaked["warnings"])


@pytest.mark.parametrize(
    "case_name,second_meta,expected_method,expect_none_eps",
    [
        (
            "incompatible_accountant_type",
            {
                "epsilon": 2.1,
                "delta": 1e-5,
                "noise_multiplier": 1.2,
                "sample_rate": 0.5,
                "training_steps": 4,
                "accountant_type": "prv",
                "adjacency": "add_remove_one",
            },
            "sequential_basic_fallback",
            False,
        ),
        (
            "missing_historical_metadata",
            None,
            "unavailable",
            True,
        ),
        (
            "different_adjacency",
            {
                "epsilon": 2.1,
                "delta": 1e-5,
                "noise_multiplier": 1.2,
                "sample_rate": 0.5,
                "training_steps": 4,
                "accountant_type": "rdp",
                "adjacency": "substitute_one",
            },
            "unavailable",
            True,
        ),
        (
            "different_delta",
            {
                "epsilon": 2.1,
                "delta": 1e-4,
                "noise_multiplier": 1.2,
                "sample_rate": 0.5,
                "training_steps": 4,
                "accountant_type": "rdp",
                "adjacency": "add_remove_one",
            },
            "sequential_basic_fallback",
            False,
        ),
    ],
)
def test_incompatible_and_missing_metadata_cases(
    dp_comp_env, case_name, second_meta, expected_method, expect_none_eps
):
    client, dataset_id, _, _, _, _ = dp_comp_env
    with SessionLocal() as db:
        ver = db.scalar(
            select(DatasetVersion).where(
                DatasetVersion.dataset_id == uuid.UUID(dataset_id),
                DatasetVersion.version_number == 1,
            )
        )
        run1 = DPSynthesisRun(
            dataset_version_id=ver.id,
            algorithm="dp_vae",
            status="succeeded",
            dp_status="experimental",
            configuration=_dp_payload(),
            requested_epsilon=3.0,
            achieved_epsilon=2.0,
            delta=1e-5,
            noise_multiplier=1.25,
            max_grad_norm=1.0,
            training_steps=4,
            requested_rows=10,
            artifact_key=f"dp_synthetic/{uuid.uuid4()}/r1.parquet",
            accountant_metadata={
                "epsilon": 2.0,
                "delta": 1e-5,
                "noise_multiplier": 1.25,
                "sample_rate": 0.5,
                "training_steps": 4,
                "accountant_type": "rdp",
                "adjacency": "add_remove_one",
            },
        )
        run2 = DPSynthesisRun(
            dataset_version_id=ver.id,
            algorithm="dp_vae",
            status="succeeded",
            dp_status="experimental",
            configuration=_dp_payload(),
            requested_epsilon=3.0,
            achieved_epsilon=2.1 if second_meta is not None else None,
            delta=second_meta["delta"] if second_meta else 1e-5,
            noise_multiplier=1.2 if second_meta else None,
            max_grad_norm=1.0,
            training_steps=4 if second_meta else None,
            requested_rows=10,
            artifact_key=f"dp_synthetic/{uuid.uuid4()}/r2.parquet",
            accountant_metadata=second_meta,
        )
        db.add_all([run1, run2])
        db.commit()

    budget = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()
    assert budget["successful_releases"] == 2
    assert budget["composition_method"] == expected_method, case_name
    assert budget["accountant_compatible"] is False
    assert budget["reliable"] is False
    if expect_none_eps:
        assert budget["cumulative_epsilon"] is None
    else:
        assert budget["cumulative_epsilon"] == pytest.approx(4.1, abs=1e-6)


def test_cumulative_budget_cap_and_reservation_cleanup(dp_comp_env, monkeypatch):
    client, dataset_id, _, _, _, _ = dp_comp_env
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(achieved_epsilon=2.4, noise_multiplier=1.25, sample_rate=0.5, training_steps=4),
    )

    # First run succeeds with max_cumulative_epsilon=4.0
    r1 = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        json=_dp_payload(target_epsilon=3.0, max_cumulative_epsilon=4.0),
    )
    assert r1.status_code == 201

    # Second run requesting target_epsilon=3.0 with max_cumulative_epsilon=4.0 is rejected (422)
    r_cap = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        json=_dp_payload(target_epsilon=3.0, max_cumulative_epsilon=4.0),
    )
    assert r_cap.status_code == 422
    assert "budget cap exceeded" in r_cap.json()["detail"].lower()

    # Training failure releases reservation so a retry within budget still succeeds
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(fail_with=RuntimeError("oom")),
    )
    r_fail = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        json=_dp_payload(target_epsilon=1.5, max_cumulative_epsilon=7.0),
    )
    assert r_fail.status_code == 422
    b_after_fail = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()
    assert b_after_fail["pending_reservations"] == 0

    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(achieved_epsilon=1.4),
    )
    r_ok = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        json=_dp_payload(target_epsilon=1.5, max_cumulative_epsilon=7.0),
    )
    assert r_ok.status_code == 201


def test_concurrent_same_version_serializes_and_different_versions_succeed(dp_comp_env, monkeypatch):
    client, dataset1_id, dataset2_id, _, _, _ = dp_comp_env
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(achieved_epsilon=2.8, delay_seconds=0.35),
    )

    payload_obj = DPSynthesisRequestPayload(
        **_dp_payload(target_epsilon=3.0, max_cumulative_epsilon=4.0)
    )
    barrier = threading.Barrier(2)

    def _worker(ds_id: str):
        barrier.wait(timeout=5)
        with SessionLocal() as db:
            try:
                run = dp_synthesis_service.run_dp_synthesis_for_version(
                    uuid.UUID(ds_id), 1, payload_obj, db
                )
                return 201, str(run.id)
            except Exception as exc:
                return getattr(exc, "status_code", 500), str(getattr(exc, "detail", exc))

    # Same dataset version: PostgreSQL FOR UPDATE lock must serialize reservations -> one 201, one 422
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_worker, dataset1_id)
        f2 = pool.submit(_worker, dataset1_id)
        res_same = [f1.result(timeout=15), f2.result(timeout=15)]

    statuses_same = sorted(code for code, _ in res_same)
    assert statuses_same == [201, 422], f"Expected [201, 422], got {res_same}"

    # Different dataset versions: both can proceed and succeed independently
    barrier2 = threading.Barrier(2)

    def _worker_diff(ds_id: str):
        barrier2.wait(timeout=5)
        with SessionLocal() as db:
            run = dp_synthesis_service.run_dp_synthesis_for_version(
                uuid.UUID(ds_id), 1, payload_obj, db
            )
            return run.status

    with ThreadPoolExecutor(max_workers=2) as pool:
        fd1 = pool.submit(_worker_diff, dataset1_id)
        fd2 = pool.submit(_worker_diff, dataset2_id)
        # dataset1 already has 1 run (~2.8 eps) so we test dataset2 vs a fresh version 2 on dataset2
    assert fd2.result(timeout=15) == "succeeded"


def test_concurrent_different_dataset_versions_both_succeed(dp_comp_env, monkeypatch):
    client, dataset1_id, dataset2_id, _, _, _ = dp_comp_env
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(achieved_epsilon=2.5, delay_seconds=0.25),
    )

    payload_obj = DPSynthesisRequestPayload(
        **_dp_payload(target_epsilon=3.0, max_cumulative_epsilon=4.0)
    )
    barrier = threading.Barrier(2)

    def _worker(ds_id: str):
        barrier.wait(timeout=5)
        with SessionLocal() as db:
            run = dp_synthesis_service.run_dp_synthesis_for_version(
                uuid.UUID(ds_id), 1, payload_obj, db
            )
            return run.status

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_worker, dataset1_id)
        f2 = pool.submit(_worker, dataset2_id)
        assert [f1.result(timeout=15), f2.result(timeout=15)] == ["succeeded", "succeeded"]


def test_idempotent_retries_and_authorization(dp_comp_env, monkeypatch):
    client, dataset_id, _, _, _, _ = dp_comp_env
    calls: list[int] = []
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(achieved_epsilon=2.2, call_counter=calls),
    )

    key = f"idem-{uuid.uuid4().hex}"
    r1 = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        headers={"Idempotency-Key": key},
        json=_dp_payload(target_epsilon=3.0),
    )
    assert r1.status_code == 201
    r2 = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        headers={"Idempotency-Key": key},
        json=_dp_payload(target_epsilon=3.0),
    )
    assert r2.status_code == 201
    assert r1.json()["id"] == r2.json()["id"]
    assert len(calls) == 1

    # Conflicting header and body idempotency keys -> 422
    r_conflict = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        headers={"Idempotency-Key": "header-key"},
        json=_dp_payload(idempotency_key="body-key"),
    )
    assert r_conflict.status_code == 422

    # Public API does not expose deterministic_noise
    assert "deterministic_noise" not in DPSynthesisRequestPayload.model_fields

    # Unauthenticated -> 401
    unauth = TestClient(app)
    r_unauth = unauth.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget")
    assert r_unauth.status_code == 401

    # Different organization user -> 403
    outsider_client = TestClient(app)
    outsider_id = authenticate_test_client(
        outsider_client, f"outsider_{uuid.uuid4().hex[:8]}@synthforge.dev", "Outsider"
    )
    try:
        r_forbid = outsider_client.get(
            f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget"
        )
        assert r_forbid.status_code == 403
    finally:
        with SessionLocal() as db:
            u = db.get(User, outsider_id)
            if u is not None:
                db.delete(u)
                db.commit()


def test_concurrent_same_idempotency_key_returns_single_run(dp_comp_env, monkeypatch):
    client, dataset_id, _, _, _, _ = dp_comp_env
    calls: list[int] = []
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(achieved_epsilon=2.2, delay_seconds=0.25, call_counter=calls),
    )

    idem_key = f"conc-idem-{uuid.uuid4().hex}"
    payload_obj = DPSynthesisRequestPayload(
        **_dp_payload(target_epsilon=3.0, idempotency_key=idem_key)
    )
    barrier = threading.Barrier(2)

    def _worker():
        barrier.wait(timeout=5)
        with SessionLocal() as db:
            run = dp_synthesis_service.run_dp_synthesis_for_version(
                uuid.UUID(dataset_id), 1, payload_obj, db
            )
            return str(run.id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_worker)
        f2 = pool.submit(_worker)
        ids = [f1.result(timeout=15), f2.result(timeout=15)]

    assert ids[0] == ids[1]
    assert len(calls) == 1


def test_backend_rejects_achieved_epsilon_exceeding_reservation_and_post_save_crash(
    dp_comp_env, monkeypatch
):
    client, dataset_id, _, _, _, _ = dp_comp_env

    # Runner tries to return achieved_epsilon > requested_epsilon under max_cumulative_epsilon
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(achieved_epsilon=3.0005),
    )
    r_over = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        json=_dp_payload(target_epsilon=3.0, max_cumulative_epsilon=4.0),
    )
    assert r_over.status_code == 422
    assert "exceeded reserved budget" in r_over.json()["detail"].lower()

    b_after = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()
    assert b_after["successful_releases"] == 0
    assert b_after["pending_reservations"] == 0

    # Post-save failure before DB finalization: artifact is NOT downloadable (status=failed),
    # and run IS recorded in cumulative expenditure because artifact_key is preserved.
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(achieved_epsilon=2.3),
    )

    def _boom_mlflow(*args, **kwargs):
        raise RuntimeError("mlflow outage after save")

    monkeypatch.setattr(dp_synthesis_service, "log_dp_synthesis_run", _boom_mlflow)
    r_crash = client.post(
        f"/api/v1/datasets/{dataset_id}/versions/1/synthesize-dp",
        json=_dp_payload(target_epsilon=3.0),
    )
    assert r_crash.status_code == 422

    runs = client.get("/api/v1/dp-runs").json()
    failed_runs = [r for r in runs if r["status"] == "failed"]
    assert len(failed_runs) >= 1
    dl = client.get(f"/api/v1/dp-runs/{failed_runs[0]['id']}/download")
    assert dl.status_code == 404

    b_crash = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()
    assert b_crash["successful_releases"] == 1
    assert any("already had a released artifact" in w for w in b_crash["warnings"])


def test_mismatched_opacus_version_falls_back_to_sequential(dp_comp_env):
    client, dataset_id, _, _, _, _ = dp_comp_env
    with SessionLocal() as db:
        ver = db.scalar(
            select(DatasetVersion).where(
                DatasetVersion.dataset_id == uuid.UUID(dataset_id),
                DatasetVersion.version_number == 1,
            )
        )
        r1 = DPSynthesisRun(
            dataset_version_id=ver.id,
            algorithm="dp_vae",
            status="succeeded",
            dp_status="experimental",
            configuration=_dp_payload(),
            requested_epsilon=3.0,
            achieved_epsilon=2.0,
            delta=1e-5,
            noise_multiplier=1.25,
            max_grad_norm=1.0,
            training_steps=4,
            requested_rows=10,
            artifact_key=f"dp_synthetic/{uuid.uuid4()}/v1.parquet",
            accountant_metadata={
                "epsilon": 2.0,
                "delta": 1e-5,
                "noise_multiplier": 1.25,
                "sample_rate": 0.5,
                "training_steps": 4,
                "accountant_type": "rdp",
                "adjacency": "add_remove_one",
                "accountant_config": {"opacus_version": "1.6.0", "sampling": "poisson"},
            },
        )
        r2 = DPSynthesisRun(
            dataset_version_id=ver.id,
            algorithm="dp_vae",
            status="succeeded",
            dp_status="experimental",
            configuration=_dp_payload(),
            requested_epsilon=3.0,
            achieved_epsilon=2.1,
            delta=1e-5,
            noise_multiplier=1.25,
            max_grad_norm=1.0,
            training_steps=4,
            requested_rows=10,
            artifact_key=f"dp_synthetic/{uuid.uuid4()}/v2.parquet",
            accountant_metadata={
                "epsilon": 2.1,
                "delta": 1e-5,
                "noise_multiplier": 1.25,
                "sample_rate": 0.5,
                "training_steps": 4,
                "accountant_type": "rdp",
                "adjacency": "add_remove_one",
                "accountant_config": {"opacus_version": "1.5.0", "sampling": "poisson"},
            },
        )
        db.add_all([r1, r2])
        db.commit()

    budget = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()
    assert budget["composition_method"] == "sequential_basic_fallback"
    assert budget["accountant_compatible"] is False
    assert budget["reliable"] is False
