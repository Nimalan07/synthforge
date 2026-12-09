import io
import uuid

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.api.v1 import jobs as jobs_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import (
    BackgroundJob,
    EvaluationRun,
    Organization,
    SynthesisRun,
    User,
)
from app.services import (
    evaluation_service,
    privacy_service,
    synthesis_service,
    utility_service,
)
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage
from app.workers.tasks.evaluation_tasks import run_evaluation_job
from app.workers.tasks.synthesis_tasks import run_synthesis_job
from tests.auth_helpers import authenticate_test_client


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(jobs_api, "storage", temp_storage)
    monkeypatch.setattr(synthesis_service, "storage", temp_storage)
    monkeypatch.setattr(evaluation_service, "storage", temp_storage)
    monkeypatch.setattr(utility_service, "storage", temp_storage)
    monkeypatch.setattr(privacy_service, "storage", temp_storage)
    return TestClient(app)


@pytest.fixture()
def org_and_dataset(isolated_env):
    suffix = uuid.uuid4().hex[:8]
    user_id = authenticate_test_client(
        isolated_env,
        f"jobs_{suffix}@synthforge.dev",
        "Jobs Tester",
    )

    r_org = isolated_env.post(
        "/api/v1/organizations/",
        json={
            "name": f"Jobs Org {suffix}",
            "owner_user_id": str(user_id),
        },
    )
    assert r_org.status_code == 201
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = isolated_env.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"Jobs Project {suffix}"},
    )
    assert r_proj.status_code == 201
    proj_id = r_proj.json()["id"]

    df = pd.DataFrame(
        {
            "age": [22, 28, 35, 41, 52, 29, 33, 47, 38, 25] * 3,
            "income": [32000, 48000, 62000, 75000, 91000, 51000, 58000, 82000, 67000, 40000] * 3,
            "segment": ["A", "B", "A", "B", "C", "A", "B", "C", "A", "B"] * 3,
            "approved": [0, 1, 1, 1, 1, 0, 1, 1, 1, 0] * 3,
        }
    )
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    r_ds = isolated_env.post(
        f"/api/v1/projects/{proj_id}/datasets/",
        files={"file": ("customers.csv", io.BytesIO(csv_bytes), "text/csv")},
        data={"name": "Customers"},
    )
    assert r_ds.status_code == 201
    dataset_id = r_ds.json()["id"]

    yield str(org_id), dataset_id

    with SessionLocal() as db:
        org = db.get(Organization, org_id)
        if org is not None:
            db.delete(org)
        user = db.get(User, user_id)
        if user is not None:
            db.delete(user)
        db.commit()


def test_synthesis_and_evaluation_jobs_end_to_end(
    isolated_env,
    org_and_dataset,
    monkeypatch,
):
    org_id, dataset_id = org_and_dataset

    class DummyAsyncResult:
        def __init__(self, task_id: str):
            self.id = task_id

    dispatched_syn: list[str] = []
    dispatched_eval: list[str] = []

    def fake_syn_delay(job_id: str):
        dispatched_syn.append(job_id)
        return DummyAsyncResult(f"celery-syn-{job_id[:8]}")

    def fake_eval_delay(job_id: str):
        dispatched_eval.append(job_id)
        return DummyAsyncResult(f"celery-eval-{job_id[:8]}")

    monkeypatch.setattr(jobs_api.run_synthesis_job, "delay", fake_syn_delay)
    monkeypatch.setattr(jobs_api.run_evaluation_job, "delay", fake_eval_delay)

    # 1. Submit synthesis job
    r_sub = isolated_env.post(
        "/api/v1/jobs/synthesis",
        json={
            "dataset_id": dataset_id,
            "version_number": 1,
            "organization_id": org_id,
            "algorithm": "gaussian_copula",
            "num_rows": 25,
            "random_seed": 42,
        },
    )
    assert r_sub.status_code == 202, r_sub.text
    sub_data = r_sub.json()
    syn_job_id = sub_data["job_id"]
    assert sub_data["status"] == "queued"
    assert sub_data["job_type"] == "synthesis"
    assert sub_data["celery_task_id"].startswith("celery-syn-")
    assert dispatched_syn == [syn_job_id]

    # Poll queued state
    r_poll_queued = isolated_env.get(f"/api/v1/jobs/{syn_job_id}")
    assert r_poll_queued.status_code == 200
    assert r_poll_queued.json()["status"] == "queued"
    assert r_poll_queued.json()["progress"] == 0
    assert r_poll_queued.json()["current_stage"] == "queued"
    assert r_poll_queued.json()["result"] is None

    # 2. Execute synthesis worker task
    result = run_synthesis_job.apply(args=[syn_job_id]).get()
    assert result["generated_rows"] == 25
    syn_run_id = result["synthesis_run_id"]

    # Poll completed state
    r_poll_done = isolated_env.get(f"/api/v1/jobs/{syn_job_id}")
    assert r_poll_done.status_code == 200
    done_data = r_poll_done.json()
    assert done_data["status"] == "completed"
    assert done_data["progress"] == 100
    assert done_data["current_stage"] == "completed"
    assert done_data["result"]["synthesis_run_id"] == syn_run_id
    assert done_data["result"]["generated_rows"] == 25

    # 3. Duplicate execution safeguard: re-running same job must not create a second SynthesisRun
    dup_res = run_synthesis_job.apply(args=[syn_job_id]).get()
    assert dup_res["synthesis_run_id"] == syn_run_id
    with SessionLocal() as db:
        job = db.get(BackgroundJob, uuid.UUID(syn_job_id))
        runs = db.query(SynthesisRun).filter(
            SynthesisRun.dataset_version_id == job.dataset_version_id
        ).all()
        assert len(runs) == 1

    # 4. Submit & execute fidelity, utility, and privacy evaluation jobs
    for eval_type, cfg in [
        ("fidelity", {}),
        ("utility", {"target_column": "approved", "task_type": "classification"}),
        ("privacy", {"sensitive_columns": ["income"]}),
    ]:
        r_ev = isolated_env.post(
            "/api/v1/jobs/evaluation",
            json={
                "synthesis_run_id": syn_run_id,
                "evaluation_type": eval_type,
                "organization_id": org_id,
                "configuration": cfg,
            },
        )
        assert r_ev.status_code == 202, r_ev.text
        ev_job_id = r_ev.json()["job_id"]
        assert r_ev.json()["evaluation_type"] == eval_type

        ev_res = run_evaluation_job.apply(args=[ev_job_id]).get()
        assert ev_res["evaluation_type"] == eval_type

        r_ev_poll = isolated_env.get(f"/api/v1/jobs/{ev_job_id}")
        assert r_ev_poll.status_code == 200
        assert r_ev_poll.json()["status"] == "completed"

        # Duplicate evaluation execution safeguard
        run_evaluation_job.apply(args=[ev_job_id]).get()

    with SessionLocal() as db:
        fidelity_runs = db.query(EvaluationRun).filter(
            EvaluationRun.synthesis_run_id == uuid.UUID(syn_run_id)
        ).all()
        assert len(fidelity_runs) == 1

    # 5. List jobs endpoint
    r_list = isolated_env.get(f"/api/v1/jobs?dataset_id={dataset_id}")
    assert r_list.status_code == 200
    assert len(r_list.json()) == 4

    # 6. Ownership safeguard
    wrong_org = str(uuid.uuid4())
    r_forbidden_sub = isolated_env.post(
        "/api/v1/jobs/synthesis",
        json={
            "dataset_id": dataset_id,
            "version_number": 1,
            "organization_id": wrong_org,
            "algorithm": "gaussian_copula",
            "num_rows": 10,
        },
    )
    assert r_forbidden_sub.status_code == 403

    r_forbidden_poll = isolated_env.get(
        f"/api/v1/jobs/{syn_job_id}?organization_id={wrong_org}"
    )
    assert r_forbidden_poll.status_code == 403


def test_job_failure_transition_and_enqueue_error(
    isolated_env,
    org_and_dataset,
    monkeypatch,
):
    org_id, dataset_id = org_and_dataset

    # 1. Enqueue failure marks job as failed
    def broken_delay(job_id: str):
        raise RuntimeError("Redis connection refused")

    monkeypatch.setattr(jobs_api.run_synthesis_job, "delay", broken_delay)
    r_enq_fail = isolated_env.post(
        "/api/v1/jobs/synthesis",
        json={
            "dataset_id": dataset_id,
            "version_number": 1,
            "organization_id": org_id,
            "algorithm": "gaussian_copula",
            "num_rows": 10,
        },
    )
    assert r_enq_fail.status_code == 503

    # 2. Execution failure marks job as failed with sanitized error
    class DummyAsyncResult:
        id = "celery-fail-test"

    monkeypatch.setattr(
        jobs_api.run_synthesis_job,
        "delay",
        lambda job_id: DummyAsyncResult(),
    )
    r_sub = isolated_env.post(
        "/api/v1/jobs/synthesis",
        json={
            "dataset_id": dataset_id,
            "version_number": 1,
            "organization_id": org_id,
            "algorithm": "gaussian_copula",
            "num_rows": 10,
        },
    )
    assert r_sub.status_code == 202
    job_id = r_sub.json()["job_id"]

    # Force a runtime error inside synthesis execution
    monkeypatch.setattr(
        "app.workers.tasks.synthesis_tasks.run_synthesis_for_version",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("Simulated\ntraceback error")),
    )
    with pytest.raises(RuntimeError):
        run_synthesis_job.apply(args=[job_id]).get()

    r_poll = isolated_env.get(f"/api/v1/jobs/{job_id}")
    assert r_poll.status_code == 200
    data = r_poll.json()
    assert data["status"] == "failed"
    assert data["progress"] == 25
    assert data["current_stage"] == "training"
    assert data["completed_at"] is not None
    assert "\n" not in data["error_message"]
    assert "Simulated traceback error" in data["error_message"]
