import io
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
import redis
from celery.exceptions import Retry, SoftTimeLimitExceeded
from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.api.v1 import jobs as jobs_api
from app.core.config import Settings, settings
from app.core.database import SessionLocal
from app.main import app
from app.models import BackgroundJob, DPSynthesisRun, DatasetVersion, Organization, SynthesisRun, User
from app.services import (
    dp_synthesis_service,
    evaluation_service,
    privacy_service,
    synthesis_service,
    utility_service,
)
from app.services.dataset import manager as dataset_manager
from app.services.dp_synthesis_service import (
    compute_dataset_version_dp_budget,
    recover_stale_dp_reservations,
)
from app.storage.local import LocalStorage
from app.workers.celery_app import celery_app
from app.workers.tasks._helpers import (
    compute_retry_countdown,
    is_transient_retryable_error,
    recover_stale_running_jobs_detailed,
)
from app.workers.tasks.evaluation_tasks import run_evaluation_job
from app.workers.tasks.maintenance_tasks import recover_stale_state
from app.workers.tasks.synthesis_tasks import run_synthesis_job
from tests.auth_helpers import authenticate_test_client


@pytest.fixture()
def rel_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(jobs_api, "storage", temp_storage)
    monkeypatch.setattr(synthesis_service, "storage", temp_storage)
    monkeypatch.setattr(dp_synthesis_service, "storage", temp_storage)
    monkeypatch.setattr(evaluation_service, "storage", temp_storage)
    monkeypatch.setattr(utility_service, "storage", temp_storage)
    monkeypatch.setattr(privacy_service, "storage", temp_storage)

    client = TestClient(app)
    suffix = uuid.uuid4().hex[:8]
    uid = authenticate_test_client(
        client, f"rel_{suffix}@synthforge.dev", "Reliability Tester"
    )
    r_org = client.post(
        "/api/v1/organizations/",
        json={"name": f"Rel Org {suffix}", "owner_user_id": str(uid)},
    )
    assert r_org.status_code == 201
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = client.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"Rel Proj {suffix}"},
    )
    assert r_proj.status_code == 201
    proj_id = uuid.UUID(r_proj.json()["id"])

    df = pd.DataFrame(
        {"age": [25, 30, 35, 40], "dept": ["IT", "HR", "IT", "HR"]}
    )
    r_ds = client.post(
        f"/api/v1/projects/{proj_id}/datasets/",
        files={
            "file": (
                "rel.csv",
                io.BytesIO(df.to_csv(index=False).encode("utf-8")),
                "text/csv",
            )
        },
        data={"name": f"Rel DS {suffix}"},
    )
    assert r_ds.status_code == 201
    dataset_id = uuid.UUID(r_ds.json()["id"])

    with SessionLocal() as db:
        ver = db.query(DatasetVersion).filter(DatasetVersion.dataset_id == dataset_id).one()
        version_id = ver.id

    yield client, uid, org_id, proj_id, dataset_id, version_id, temp_storage

    with SessionLocal() as db:
        org = db.get(Organization, org_id)
        if org is not None:
            db.delete(org)
        user = db.get(User, uid)
        if user is not None:
            db.delete(user)
        db.commit()


def test_celery_timeout_beat_and_redis_configuration():
    assert settings.CELERY_TASK_TIME_LIMIT > settings.CELERY_TASK_SOFT_TIME_LIMIT > 0
    assert settings.CELERY_BROKER_VISIBILITY_TIMEOUT > settings.CELERY_TASK_TIME_LIMIT

    with pytest.raises(ValueError, match="exceed CELERY_TASK_SOFT_TIME_LIMIT"):
        Settings(CELERY_TASK_SOFT_TIME_LIMIT=100, CELERY_TASK_TIME_LIMIT=100)
    with pytest.raises(ValueError, match="exceed CELERY_TASK_TIME_LIMIT"):
        Settings(
            CELERY_TASK_SOFT_TIME_LIMIT=100,
            CELERY_TASK_TIME_LIMIT=200,
            CELERY_BROKER_VISIBILITY_TIMEOUT=200,
        )

    assert celery_app.conf.task_soft_time_limit == settings.CELERY_TASK_SOFT_TIME_LIMIT
    assert celery_app.conf.task_time_limit == settings.CELERY_TASK_TIME_LIMIT
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.task_reject_on_worker_lost is True
    assert celery_app.conf.worker_prefetch_multiplier == 1
    assert celery_app.conf.result_expires == settings.CELERY_RESULT_EXPIRES
    assert (
        celery_app.conf.broker_transport_options["visibility_timeout"]
        == settings.CELERY_BROKER_VISIBILITY_TIMEOUT
    )

    assert "app.workers.tasks.maintenance_tasks.recover_stale_state" in celery_app.tasks
    assert (
        celery_app.conf.task_routes["app.workers.tasks.maintenance_tasks.*"]["queue"]
        == "maintenance"
    )
    beat_entry = celery_app.conf.beat_schedule["recover-stale-jobs-and-dp-reservations"]
    assert beat_entry["task"] == "app.workers.tasks.maintenance_tasks.recover_stale_state"
    assert beat_entry["options"]["queue"] == "maintenance"

    # Real Redis broker and result backend ping
    assert redis.Redis.from_url(settings.CELERY_BROKER_URL).ping() is True
    assert redis.Redis.from_url(settings.CELERY_RESULT_BACKEND).ping() is True


def test_soft_timeout_and_retry_policies(rel_env, monkeypatch):
    client, uid, org_id, proj_id, dataset_id, version_id, _ = rel_env

    # Retry classification & exponential backoff bounds
    assert is_transient_retryable_error(ConnectionError("redis reset")) is True
    assert is_transient_retryable_error(TimeoutError("db timeout")) is True
    assert is_transient_retryable_error(ValueError("bad config")) is False
    assert is_transient_retryable_error(SoftTimeLimitExceeded()) is False
    c0 = compute_retry_countdown(0)
    c1 = compute_retry_countdown(1)
    assert settings.CELERY_RETRY_BACKOFF_BASE_SECONDS <= c0 <= settings.CELERY_RETRY_BACKOFF_MAX_SECONDS
    assert c1 >= c0

    # 1. SoftTimeLimitExceeded -> failed without retry, preserves last progress & stage
    monkeypatch.setattr(
        jobs_api.run_synthesis_job,
        "delay",
        lambda jid: type("R", (), {"id": f"st-{jid[:8]}"})(),
    )
    r_sub = client.post(
        "/api/v1/jobs/synthesis",
        json={
            "dataset_id": str(dataset_id),
            "version_number": 1,
            "organization_id": str(org_id),
            "algorithm": "gaussian_copula",
            "num_rows": 10,
        },
    )
    assert r_sub.status_code == 202
    soft_job_id = r_sub.json()["job_id"]

    monkeypatch.setattr(
        "app.workers.tasks.synthesis_tasks.run_synthesis_for_version",
        lambda **kwargs: (_ for _ in ()).throw(SoftTimeLimitExceeded()),
    )
    with pytest.raises(SoftTimeLimitExceeded):
        run_synthesis_job.apply(args=[soft_job_id]).get()

    st = client.get(f"/api/v1/jobs/{soft_job_id}").json()
    assert st["status"] == "failed"
    assert "soft time limit" in st["error_message"].lower()
    assert st["progress"] == 25
    assert st["current_stage"] == "training"
    assert st["retry_count"] == 0

    # 2. Transient error before artifact creation triggers bounded retry & increments retry_count
    r_sub2 = client.post(
        "/api/v1/jobs/synthesis",
        json={
            "dataset_id": str(dataset_id),
            "version_number": 1,
            "organization_id": str(org_id),
            "algorithm": "gaussian_copula",
            "num_rows": 10,
        },
    )
    retry_job_id = r_sub2.json()["job_id"]

    monkeypatch.setattr(
        "app.workers.tasks.synthesis_tasks.run_synthesis_for_version",
        lambda **kwargs: (_ for _ in ()).throw(ConnectionError("transient storage outage")),
    )
    # In eager apply(), retries exhaust max_retries and raise ConnectionError after recording retries
    with pytest.raises(ConnectionError):
        run_synthesis_job.apply(args=[retry_job_id]).get()

    st2 = client.get(f"/api/v1/jobs/{retry_job_id}").json()
    assert st2["status"] == "failed"
    assert st2["retry_count"] == settings.CELERY_MAX_RETRIES

    # 3. Artifact-safe retry guard: if synthesis_run_id is already set, transient error does NOT retry
    with SessionLocal() as db:
        syn_run = SynthesisRun(
            dataset_version_id=version_id,
            algorithm="gaussian_copula",
            status="succeeded",
            configuration={},
            requested_rows=10,
            generated_rows=10,
        )
        db.add(syn_run)
        db.flush()
        guarded_job = BackgroundJob(
            job_type="synthesis",
            status="queued",
            progress=0,
            current_stage="queued",
            user_id=uid,
            organization_id=org_id,
            project_id=proj_id,
            dataset_id=dataset_id,
            dataset_version_id=version_id,
            synthesis_run_id=syn_run.id,
            configuration={"algorithm": "gaussian_copula", "num_rows": 10},
        )
        db.add(guarded_job)
        db.commit()
        guarded_id = str(guarded_job.id)

    res_guarded = run_synthesis_job.apply(args=[guarded_id]).get()
    assert res_guarded["skipped"] == "duplicate_synthesis_run"


def test_stale_background_job_recovery_postgres(rel_env):
    _, uid, org_id, proj_id, dataset_id, version_id, _ = rel_env
    now = datetime.now(timezone.utc)
    old = now - timedelta(seconds=3600)

    with SessionLocal() as db:
        # 1. Recently updated running job -> untouched
        recent_job = BackgroundJob(
            job_type="synthesis",
            status="running",
            progress=40,
            current_stage="training",
            user_id=uid,
            organization_id=org_id,
            project_id=proj_id,
            dataset_id=dataset_id,
            dataset_version_id=version_id,
            started_at=old,
            last_heartbeat_at=now - timedelta(seconds=10),
        )
        # 2. Stale running job with active Celery task -> skipped & heartbeat touched
        active_job = BackgroundJob(
            job_type="synthesis",
            status="running",
            progress=35,
            current_stage="training",
            celery_task_id="active-celery-123",
            user_id=uid,
            organization_id=org_id,
            project_id=proj_id,
            dataset_id=dataset_id,
            dataset_version_id=version_id,
            started_at=old,
            last_heartbeat_at=old,
        )
        # 3. Stale running job with missing Celery task & no domain run -> marked failed, preserves progress/stage
        lost_job = BackgroundJob(
            job_type="synthesis",
            status="running",
            progress=55,
            current_stage="training",
            celery_task_id="missing-celery-999",
            user_id=uid,
            organization_id=org_id,
            project_id=proj_id,
            dataset_id=dataset_id,
            dataset_version_id=version_id,
            started_at=old,
            last_heartbeat_at=old,
        )
        # 4. Stale running job whose domain run already succeeded -> reconciled completed (100%)
        done_run = SynthesisRun(
            dataset_version_id=version_id,
            algorithm="gaussian_copula",
            status="succeeded",
            configuration={},
            requested_rows=10,
            generated_rows=10,
            completed_at=now,
        )
        db.add(done_run)
        db.flush()
        reconcile_done_job = BackgroundJob(
            job_type="synthesis",
            status="running",
            progress=90,
            current_stage="logging_metrics",
            user_id=uid,
            organization_id=org_id,
            project_id=proj_id,
            dataset_id=dataset_id,
            dataset_version_id=version_id,
            synthesis_run_id=done_run.id,
            started_at=old,
            last_heartbeat_at=old,
        )
        # 5. Stale running job whose domain run failed -> marked failed with domain error
        fail_run = SynthesisRun(
            dataset_version_id=version_id,
            algorithm="ctgan",
            status="failed",
            configuration={},
            requested_rows=10,
            error_message="CTGAN exploded",
            completed_at=now,
        )
        db.add(fail_run)
        db.flush()
        reconcile_fail_job = BackgroundJob(
            job_type="synthesis",
            status="running",
            progress=25,
            current_stage="training",
            user_id=uid,
            organization_id=org_id,
            project_id=proj_id,
            dataset_id=dataset_id,
            dataset_version_id=version_id,
            synthesis_run_id=fail_run.id,
            started_at=old,
            last_heartbeat_at=old,
        )
        db.add_all([recent_job, active_job, lost_job, reconcile_done_job, reconcile_fail_job])
        db.commit()
        ids = (
            recent_job.id,
            active_job.id,
            lost_job.id,
            reconcile_done_job.id,
            reconcile_fail_job.id,
        )

    # Concurrent recovery invocations against PostgreSQL advisory lock
    barrier = threading.Barrier(2)

    def _run_rec():
        barrier.wait(timeout=5)
        with SessionLocal() as db:
            return recover_stale_running_jobs_detailed(
                db,
                stale_after_seconds=1800,
                active_task_ids={"active-celery-123"},
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_run_rec)
        f2 = pool.submit(_run_rec)
        res1, res2 = f1.result(timeout=10), f2.result(timeout=10)

    total_marked = res1["marked_failed"] + res2["marked_failed"]
    total_reconciled = res1["reconciled_completed"] + res2["reconciled_completed"]
    assert total_marked == 2
    assert total_reconciled == 1

    # Repeated recovery invocation -> idempotent (0 changes)
    with SessionLocal() as db:
        res3 = recover_stale_running_jobs_detailed(
            db, stale_after_seconds=1800, active_task_ids={"active-celery-123"}
        )
        assert res3["marked_failed"] == 0
        assert res3["reconciled_completed"] == 0

        r_recent, r_active, r_lost, r_done, r_fail = [db.get(BackgroundJob, jid) for jid in ids]
        assert r_recent.status == "running"
        assert r_active.status == "running"
        assert r_lost.status == "failed"
        assert r_lost.progress == 55
        assert r_lost.current_stage == "training"
        assert r_done.status == "completed"
        assert r_done.progress == 100
        assert r_done.current_stage == "completed"
        assert r_fail.status == "failed"
        assert r_fail.error_message == "CTGAN exploded"


def test_stale_dp_reservation_recovery_safety(rel_env, monkeypatch):
    _, _, _, _, dataset_id, version_id, temp_storage = rel_env
    now = datetime.now(timezone.utc)
    old = now - timedelta(seconds=3600)

    with SessionLocal() as db:
        # 1. Stale DP run WITHOUT artifact -> released
        no_art = DPSynthesisRun(
            dataset_version_id=version_id,
            algorithm="dp_vae",
            status="running",
            dp_status="experimental",
            configuration={"output_format": "parquet"},
            requested_epsilon=3.0,
            delta=1e-5,
            max_grad_norm=1.0,
            requested_rows=10,
            started_at=old,
        )
        # 2. Stale DP run WITH artifact on disk (even before DB commit of artifact_key) -> preserved!
        with_art = DPSynthesisRun(
            dataset_version_id=version_id,
            algorithm="dp_vae",
            status="running",
            dp_status="experimental",
            configuration={"output_format": "parquet"},
            requested_epsilon=3.0,
            achieved_epsilon=2.4,
            delta=1e-5,
            noise_multiplier=1.25,
            max_grad_norm=1.0,
            training_steps=4,
            requested_rows=10,
            accountant_metadata={
                "epsilon": 2.4,
                "delta": 1e-5,
                "noise_multiplier": 1.25,
                "sample_rate": 0.5,
                "training_steps": 4,
                "accountant_type": "rdp",
                "adjacency": "add_remove_one",
            },
            started_at=old,
        )
        db.add_all([no_art, with_art])
        db.commit()
        no_art_id, with_art_id = no_art.id, with_art.id

    art_path = temp_storage.get_path(
        f"dp_synthetic/{with_art_id}/dp_synthetic_data.parquet"
    )
    art_path.parent.mkdir(parents=True, exist_ok=True)
    art_path.write_bytes(b"parquet-placeholder")

    with SessionLocal() as db:
        counts = recover_stale_dp_reservations(db, stale_after_seconds=1800)
        assert counts["released_reservations"] == 1
        assert counts["preserved_with_artifact"] == 1

        ver = db.get(DatasetVersion, version_id)
        budget = compute_dataset_version_dp_budget(dataset_id, ver, db)
        # Released no_art is excluded; preserved with_art remains counted!
        assert budget.pending_reservations == 0
        assert budget.successful_releases == 1
        assert budget.cumulative_epsilon > 0
        assert db.get(DPSynthesisRun, no_art_id).artifact_key is None
        assert db.get(DPSynthesisRun, with_art_id).artifact_key is not None

    # 3. Ambiguous storage failure -> reservation is NOT released
    with SessionLocal() as db:
        ambig = DPSynthesisRun(
            dataset_version_id=version_id,
            algorithm="dp_vae",
            status="running",
            dp_status="experimental",
            configuration={"output_format": "parquet"},
            requested_epsilon=2.0,
            delta=1e-5,
            max_grad_norm=1.0,
            requested_rows=10,
            started_at=old,
        )
        db.add(ambig)
        db.commit()
        ambig_id = ambig.id

    monkeypatch.setattr(
        temp_storage,
        "get_path",
        lambda key: (_ for _ in ()).throw(OSError("storage unreachable")),
    )
    with SessionLocal() as db:
        counts_ambig = recover_stale_dp_reservations(db, stale_after_seconds=1800)
        assert counts_ambig["ambiguous_skipped"] == 1
        assert counts_ambig["released_reservations"] == 0
        assert db.get(DPSynthesisRun, ambig_id).status == "running"

    # 4. Beat task entrypoint runs cleanly
    beat_res = recover_stale_state.apply().get()
    assert "jobs" in beat_res and "dp_reservations" in beat_res
