import io
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import pytest
from celery.exceptions import SoftTimeLimitExceeded
from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.api.v1 import jobs as jobs_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import BackgroundJob, DPSynthesisRun, Organization, User
from app.schemas.job import DPSynthesisJobCreate
from app.services import dp_synthesis_service
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage
from app.workers.celery_app import celery_app
from app.workers.tasks.dp_tasks import run_dp_synthesis_job
from tests.auth_helpers import authenticate_test_client


def _stub_dp_runner(
    *,
    achieved_epsilon: float = 2.4,
    delta: float = 1e-5,
    call_counter: list[int] | None = None,
    fail_exc: Exception | None = None,
):
    def _runner(input_path, output_path, config, input_format="csv"):
        if call_counter is not None:
            call_counter.append(1)
        if fail_exc is not None:
            raise fail_exc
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
                "noise_multiplier": 1.25,
                "max_grad_norm": config.max_grad_norm,
                "sample_rate": 0.5,
                "epochs": config.epochs,
                "training_steps": 4,
                "accountant_type": "rdp",
                "adjacency": "add_remove_one",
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
def dp_async_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(jobs_api, "storage", temp_storage)
    monkeypatch.setattr(dp_synthesis_service, "storage", temp_storage)
    monkeypatch.setattr(dp_synthesis_service, "log_dp_synthesis_run", lambda payload: None)

    client = TestClient(app)
    suffix = uuid.uuid4().hex[:8]
    uid = authenticate_test_client(
        client, f"dpasync_{suffix}@synthforge.dev", "DP Async Tester"
    )
    r_org = client.post(
        "/api/v1/organizations/",
        json={"name": f"DP Async Org {suffix}", "owner_user_id": str(uid)},
    )
    assert r_org.status_code == 201
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = client.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"DP Async Proj {suffix}"},
    )
    assert r_proj.status_code == 201
    proj_id = r_proj.json()["id"]

    df = pd.DataFrame(
        {
            "customer_id": [1, 2, 3, 4],
            "age": [24, 31, 45, 52],
            "dept": ["IT", "HR", "IT", "HR"],
        }
    )
    r_ds = client.post(
        f"/api/v1/projects/{proj_id}/datasets/",
        files={
            "file": (
                "dp_async.csv",
                io.BytesIO(df.to_csv(index=False).encode("utf-8")),
                "text/csv",
            )
        },
        data={"name": f"DP Async DS {suffix}"},
    )
    assert r_ds.status_code == 201
    dataset_id = r_ds.json()["id"]

    yield client, uid, org_id, dataset_id, temp_storage

    with SessionLocal() as db:
        org = db.get(Organization, org_id)
        if org is not None:
            db.delete(org)
        user = db.get(User, uid)
        if user is not None:
            db.delete(user)
        db.commit()


def _dp_job_body(dataset_id: str, org_id: uuid.UUID, **overrides):
    body = {
        "dataset_id": dataset_id,
        "version_number": 1,
        "organization_id": str(org_id),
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
    body.update(overrides)
    return body


def test_queue_routing_and_gpu_worker_defaults(dp_async_env, monkeypatch):
    client, _, org_id, dataset_id, _ = dp_async_env

    assert celery_app.conf.task_routes["app.workers.tasks.synthesis_tasks.*"]["queue"] == "cpu_synthesis"
    assert celery_app.conf.task_routes["app.workers.tasks.dp_tasks.*"]["queue"] == "isolated_training"
    assert celery_app.conf.task_routes["app.workers.tasks.evaluation_tasks.*"]["queue"] == "evaluation"
    assert celery_app.conf.task_routes["app.workers.tasks.maintenance_tasks.*"]["queue"] == "maintenance"
    assert settings.CELERY_ISOLATED_CONCURRENCY == 1
    assert settings.CELERY_CPU_CONCURRENCY >= 1
    assert settings.CELERY_WORKER_POOL == "solo"
    assert "deterministic_noise" not in DPSynthesisJobCreate.model_fields

    cpu_calls: list[str] = []
    gpu_calls: list[tuple[str, str]] = []

    monkeypatch.setattr(
        jobs_api.run_synthesis_job,
        "delay",
        lambda jid: (cpu_calls.append(jid), type("R", (), {"id": f"cpu-{jid[:8]}"})())[1],
    )
    monkeypatch.setattr(
        jobs_api.run_synthesis_job,
        "apply_async",
        lambda args, queue: (
            gpu_calls.append((args[0], queue)),
            type("R", (), {"id": f"gpu-{args[0][:8]}"})(),
        )[1],
    )

    r_cpu = client.post(
        "/api/v1/jobs/synthesis",
        json={
            "dataset_id": dataset_id,
            "version_number": 1,
            "organization_id": str(org_id),
            "algorithm": "gaussian_copula",
            "num_rows": 10,
        },
    )
    assert r_cpu.status_code == 202
    assert len(cpu_calls) == 1 and len(gpu_calls) == 0

    r_gpu_ctgan = client.post(
        "/api/v1/jobs/synthesis",
        json={
            "dataset_id": dataset_id,
            "version_number": 1,
            "organization_id": str(org_id),
            "algorithm": "ctgan",
            "num_rows": 10,
            "parameters": {"enable_gpu": True, "epochs": 1},
        },
    )
    assert r_gpu_ctgan.status_code == 202
    assert gpu_calls[-1][1] == "isolated_training"


def test_async_dp_workflow_idempotency_and_duplicate_delivery(dp_async_env, monkeypatch):
    client, _, org_id, dataset_id, _ = dp_async_env
    calls: list[int] = []
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(achieved_epsilon=2.4, call_counter=calls),
    )

    dispatched: list[str] = []
    monkeypatch.setattr(
        jobs_api.run_dp_synthesis_job,
        "delay",
        lambda jid: (dispatched.append(jid), type("R", (), {"id": f"dp-{jid[:8]}"})())[1],
    )

    # Invalid request rejected before reservation
    r_bad = client.post(
        "/api/v1/jobs/dp-synthesis",
        json=_dp_job_body(dataset_id, org_id, target_epsilon=-1.0),
    )
    assert r_bad.status_code == 422

    # Valid submission returns 202 with linked dp_synthesis_run_id and active reservation
    idem_key = f"dp-idem-{uuid.uuid4().hex}"
    r1 = client.post(
        "/api/v1/jobs/dp-synthesis",
        headers={"Idempotency-Key": idem_key},
        json=_dp_job_body(dataset_id, org_id, max_cumulative_epsilon=4.0),
    )
    assert r1.status_code == 202
    j1 = r1.json()
    job_id = j1["job_id"]
    dp_run_id = j1["dp_synthesis_run_id"]
    assert dp_run_id is not None
    assert j1["job_type"] == "dp_synthesis"
    assert dispatched == [job_id]

    # Budget shows pending reservation before worker executes
    b_pending = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()
    assert b_pending["pending_reservations"] == 1
    assert b_pending["reserved_epsilon"] == pytest.approx(3.0)

    # Duplicate Idempotency-Key returns same job/run without new reservation; payload mismatch -> 409
    r2 = client.post(
        "/api/v1/jobs/dp-synthesis",
        headers={"Idempotency-Key": idem_key},
        json=_dp_job_body(dataset_id, org_id, max_cumulative_epsilon=4.0),
    )
    assert r2.status_code == 202
    assert r2.json()["job_id"] == job_id
    assert r2.json()["dp_synthesis_run_id"] == dp_run_id
    assert len(dispatched) == 1

    r_conf = client.post(
        "/api/v1/jobs/dp-synthesis",
        headers={"Idempotency-Key": idem_key},
        json=_dp_job_body(dataset_id, org_id, num_rows=20, max_cumulative_epsilon=4.0),
    )
    assert r_conf.status_code == 409

    # Execute Celery DP task
    res = run_dp_synthesis_job.apply(args=[job_id]).get()
    assert res["dp_synthesis_run_id"] == dp_run_id
    assert res["achieved_epsilon"] == pytest.approx(2.4)
    assert len(calls) == 1

    # Duplicate task delivery never retrains
    res_dup = run_dp_synthesis_job.apply(args=[job_id]).get()
    assert res_dup == res
    assert len(calls) == 1

    job_status = client.get(f"/api/v1/jobs/{job_id}").json()
    assert job_status["status"] == "completed"
    assert job_status["progress"] == 100
    assert job_status["current_stage"] == "completed"
    assert job_status["dp_synthesis_run_id"] == dp_run_id

    dp_detail = client.get(f"/api/v1/dp-runs/{dp_run_id}").json()
    assert dp_detail["status"] == "succeeded"
    assert dp_detail["accountant_metadata"]["accountant_type"] == "rdp"


def test_async_dp_enqueue_failure_and_concurrent_budget_cap(dp_async_env, monkeypatch):
    client, _, org_id, dataset_id, _ = dp_async_env

    # 1. Ambiguous broker publication failure retains DP reservation in durable outbox (503)
    #    and idempotent retry re-dispatches cleanly without creating a second reservation.
    monkeypatch.setattr(
        jobs_api.run_dp_synthesis_job,
        "delay",
        lambda jid: (_ for _ in ()).throw(ConnectionError("broker ack lost")),
    )
    idem_outbox = f"outbox-{uuid.uuid4().hex}"
    r_503 = client.post(
        "/api/v1/jobs/dp-synthesis",
        headers={"Idempotency-Key": idem_outbox},
        json=_dp_job_body(dataset_id, org_id, max_cumulative_epsilon=4.0),
    )
    assert r_503.status_code == 503
    b_after_503 = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()
    assert b_after_503["pending_reservations"] == 1
    assert b_after_503["reserved_epsilon"] == pytest.approx(3.0)

    # Idempotent retry once broker recovers re-dispatches the SAME reservation
    monkeypatch.setattr(
        jobs_api.run_dp_synthesis_job,
        "delay",
        lambda jid: type("R", (), {"id": f"rec-{jid[:8]}"})(),
    )
    r_retry = client.post(
        "/api/v1/jobs/dp-synthesis",
        headers={"Idempotency-Key": idem_outbox},
        json=_dp_job_body(dataset_id, org_id, max_cumulative_epsilon=4.0),
    )
    assert r_retry.status_code == 202
    assert r_retry.json()["celery_task_id"].startswith("rec-")
    b_after_retry = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()
    assert b_after_retry["pending_reservations"] == 1

    # Release that reservation safely so concurrent cap test starts clean
    with SessionLocal() as db:
        dp_synthesis_service.release_dp_reservation_safely(
            uuid.UUID(r_retry.json()["dp_synthesis_run_id"]),
            "test cleanup",
            db,
        )

    # 2. Concurrent submissions against same DatasetVersion respect max_cumulative_epsilon
    monkeypatch.setattr(
        jobs_api.run_dp_synthesis_job,
        "delay",
        lambda jid: type("R", (), {"id": f"c-{jid[:8]}"})(),
    )
    headers = dict(client.headers)
    body = _dp_job_body(dataset_id, org_id, target_epsilon=3.0, max_cumulative_epsilon=4.0)
    barrier = threading.Barrier(2)

    def _submit():
        c = TestClient(app)
        c.headers.update(headers)
        barrier.wait(timeout=5)
        return c.post("/api/v1/jobs/dp-synthesis", json=body).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_submit)
        f2 = pool.submit(_submit)
        codes = sorted([f1.result(timeout=15), f2.result(timeout=15)])

    assert codes == [202, 422]


def test_async_dp_failure_modes_retry_and_post_artifact_safety(dp_async_env, monkeypatch):
    client, _, org_id, dataset_id, _ = dp_async_env
    monkeypatch.setattr(
        jobs_api.run_dp_synthesis_job,
        "delay",
        lambda jid: type("R", (), {"id": f"f-{jid[:8]}"})(),
    )

    # 1. Permanent failure (ValueError) does not retry and releases reservation
    r_perm = client.post(
        "/api/v1/jobs/dp-synthesis",
        json=_dp_job_body(dataset_id, org_id, max_cumulative_epsilon=5.0),
    )
    perm_jid = r_perm.json()["job_id"]
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(fail_exc=ValueError("bad bounds")),
    )
    with pytest.raises(ValueError):
        run_dp_synthesis_job.apply(args=[perm_jid]).get()

    st_perm = client.get(f"/api/v1/jobs/{perm_jid}").json()
    assert st_perm["status"] == "failed"
    assert st_perm["retry_count"] == 0
    assert client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()["pending_reservations"] == 0

    # 2. Transient failure (ConnectionError) retries up to max_retries then releases reservation
    r_trans = client.post(
        "/api/v1/jobs/dp-synthesis",
        json=_dp_job_body(dataset_id, org_id, max_cumulative_epsilon=5.0),
    )
    trans_jid = r_trans.json()["job_id"]
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(fail_exc=ConnectionError("transient drop")),
    )
    with pytest.raises(ConnectionError):
        run_dp_synthesis_job.apply(args=[trans_jid]).get()

    st_trans = client.get(f"/api/v1/jobs/{trans_jid}").json()
    assert st_trans["status"] == "failed"
    assert st_trans["retry_count"] == settings.CELERY_MAX_RETRIES
    assert client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()["pending_reservations"] == 0

    # 3. SoftTimeLimitExceeded releases reservation safely without retry
    r_soft = client.post(
        "/api/v1/jobs/dp-synthesis",
        json=_dp_job_body(dataset_id, org_id, max_cumulative_epsilon=5.0),
    )
    soft_jid = r_soft.json()["job_id"]
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(fail_exc=SoftTimeLimitExceeded()),
    )
    with pytest.raises(SoftTimeLimitExceeded):
        run_dp_synthesis_job.apply(args=[soft_jid]).get()

    st_soft = client.get(f"/api/v1/jobs/{soft_jid}").json()
    assert st_soft["status"] == "failed"
    assert "soft time limit" in st_soft["error_message"].lower()
    assert client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()["pending_reservations"] == 0

    # 4. Achieved epsilon > requested epsilon under max_cumulative_epsilon -> rejected before artifact save
    r_over = client.post(
        "/api/v1/jobs/dp-synthesis",
        json=_dp_job_body(dataset_id, org_id, target_epsilon=3.0, max_cumulative_epsilon=5.0),
    )
    over_jid = r_over.json()["job_id"]
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(achieved_epsilon=3.005),
    )
    with pytest.raises(ValueError, match="exceeded reserved budget"):
        run_dp_synthesis_job.apply(args=[over_jid]).get()

    assert client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()["successful_releases"] == 0

    # 5. Post-artifact failure preserves privacy expenditure
    r_post = client.post(
        "/api/v1/jobs/dp-synthesis",
        json=_dp_job_body(dataset_id, org_id, target_epsilon=3.0, max_cumulative_epsilon=5.0),
    )
    post_jid = r_post.json()["job_id"]
    monkeypatch.setattr(
        dp_synthesis_service,
        "run_dp_synthesis_file",
        _stub_dp_runner(achieved_epsilon=2.3),
    )
    monkeypatch.setattr(
        dp_synthesis_service,
        "log_dp_synthesis_run",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("mlflow down post-save")),
    )
    with pytest.raises(RuntimeError):
        run_dp_synthesis_job.apply(args=[post_jid]).get()

    b_post = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/dp-budget").json()
    assert b_post["successful_releases"] == 1
    assert b_post["cumulative_epsilon"] > 0


def test_concurrent_dp_worker_execution_claim_and_active_redelivery(dp_async_env, monkeypatch):
    client, _, org_id, dataset_id, _ = dp_async_env
    monkeypatch.setattr(
        jobs_api.run_dp_synthesis_job,
        "delay",
        lambda jid: type("R", (), {"id": f"lock-{jid[:8]}"})(),
    )

    r_sub = client.post(
        "/api/v1/jobs/dp-synthesis",
        json=_dp_job_body(dataset_id, org_id, target_epsilon=3.0),
    )
    assert r_sub.status_code == 202
    job_id = r_sub.json()["job_id"]
    dp_run_id = uuid.UUID(r_sub.json()["dp_synthesis_run_id"])

    started_evt = threading.Event()
    release_evt = threading.Event()
    calls: list[int] = []

    def _blocking_runner(input_path, output_path, config, input_format="csv"):
        calls.append(1)
        started_evt.set()
        release_evt.wait(timeout=10)
        return _stub_dp_runner(achieved_epsilon=2.4)(
            input_path, output_path, config, input_format
        )

    monkeypatch.setattr(dp_synthesis_service, "run_dp_synthesis_file", _blocking_runner)

    with ThreadPoolExecutor(max_workers=2) as pool:
        # Worker A starts and blocks mid-training while holding the PostgreSQL advisory lock
        fut_a = pool.submit(lambda: run_dp_synthesis_job.apply(args=[job_id]).get())
        assert started_evt.wait(timeout=5)

        # Worker B attempts duplicate execution while Worker A is actively training
        fut_b = pool.submit(lambda: run_dp_synthesis_job.apply(args=[job_id]).get())
        res_b = fut_b.result(timeout=10)
        assert (
            res_b.get("status") == "skipped_duplicate"
            or res_b.get("skipped") == "dp_run_actively_owned_by_another_worker"
        )

        # Stale recovery running while Worker A holds the advisory lock must skip it
        with SessionLocal() as db:
            rec = dp_synthesis_service.recover_stale_dp_reservations(
                db, stale_after_seconds=-1
            )
            assert rec["skipped_active"] == 1
            assert rec["released_reservations"] == 0

        release_evt.set()
        res_a = fut_a.result(timeout=10)
        assert res_a["dp_synthesis_run_id"] == str(dp_run_id)

    assert len(calls) == 1

    # Direct concurrent calls to execute_reserved_dp_synthesis_run on the same DPSynthesisRun:
    # only one acquires the PostgreSQL advisory lock.
    r_sub2 = client.post(
        "/api/v1/jobs/dp-synthesis",
        json=_dp_job_body(dataset_id, org_id, target_epsilon=3.0),
    )
    assert r_sub2.status_code == 202
    dp_run2_id = uuid.UUID(r_sub2.json()["dp_synthesis_run_id"])

    started2 = threading.Event()
    release2 = threading.Event()
    calls2: list[int] = []

    def _blocking_runner2(input_path, output_path, config, input_format="csv"):
        calls2.append(1)
        started2.set()
        release2.wait(timeout=10)
        return _stub_dp_runner(achieved_epsilon=2.4)(
            input_path, output_path, config, input_format
        )

    monkeypatch.setattr(dp_synthesis_service, "run_dp_synthesis_file", _blocking_runner2)

    from app.schemas.dp_synthesis import DPSynthesisRequestPayload

    payload_obj = DPSynthesisRequestPayload(**{
        k: v
        for k, v in _dp_job_body(dataset_id, org_id, target_epsilon=3.0).items()
        if k not in {"dataset_id", "version_number", "organization_id"}
    })

    def _exec_direct():
        with SessionLocal() as db:
            try:
                dp_synthesis_service.execute_reserved_dp_synthesis_run(
                    run_id=dp_run2_id,
                    dataset_id=uuid.UUID(dataset_id),
                    version_number=1,
                    payload=payload_obj,
                    db=db,
                    release_on_failure=False,
                )
                return "executed"
            except dp_synthesis_service.DPExecutionAlreadyOwnedError:
                return "locked_out"

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_exec_direct)
        assert started2.wait(timeout=5)
        f2 = pool.submit(_exec_direct)
        assert f2.result(timeout=10) == "locked_out"
        release2.set()
        assert f1.result(timeout=10) == "executed"

    assert len(calls2) == 1

