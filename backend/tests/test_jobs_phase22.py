import io
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1 import datasets as datasets_api
from app.api.v1 import jobs as jobs_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import BackgroundJob, Organization, User
from app.services import (
    evaluation_service,
    privacy_service,
    synthesis_service,
    utility_service,
)
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage
from app.workers.tasks._helpers import (
    claim_queued_job,
    mark_job_failed,
    update_job_progress,
)
from app.workers.tasks.evaluation_tasks import run_evaluation_job
from app.workers.tasks.synthesis_tasks import run_synthesis_job
from tests.auth_helpers import authenticate_test_client


def _create_tenant_with_dataset(tmp_path, monkeypatch, suffix: str):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(jobs_api, "storage", temp_storage)
    monkeypatch.setattr(synthesis_service, "storage", temp_storage)
    monkeypatch.setattr(evaluation_service, "storage", temp_storage)
    monkeypatch.setattr(utility_service, "storage", temp_storage)
    monkeypatch.setattr(privacy_service, "storage", temp_storage)

    client = TestClient(app)
    user_id = authenticate_test_client(
        client,
        f"p22_{suffix}@synthforge.dev",
        f"Phase22 {suffix}",
    )
    r_org = client.post(
        "/api/v1/organizations/",
        json={"name": f"P22 Org {suffix}", "owner_user_id": str(user_id)},
    )
    assert r_org.status_code == 201
    org_id = uuid.UUID(r_org.json()["id"])

    r_proj = client.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"P22 Proj {suffix}"},
    )
    assert r_proj.status_code == 201
    proj_id = uuid.UUID(r_proj.json()["id"])

    df = pd.DataFrame(
        {
            "age": [22, 28, 35, 41, 52, 29, 33, 47, 38, 25] * 2,
            "income": [32000, 48000, 62000, 75000, 91000, 51000, 58000, 82000, 67000, 40000] * 2,
            "approved": [0, 1, 1, 1, 1, 0, 1, 1, 1, 0] * 2,
        }
    )
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    r_ds = client.post(
        f"/api/v1/projects/{proj_id}/datasets/",
        files={"file": ("p22.csv", io.BytesIO(csv_bytes), "text/csv")},
        data={"name": f"P22 DS {suffix}"},
    )
    assert r_ds.status_code == 201
    dataset_id = uuid.UUID(r_ds.json()["id"])
    return client, user_id, org_id, proj_id, dataset_id


@pytest.fixture()
def two_tenants(tmp_path, monkeypatch):
    s1 = uuid.uuid4().hex[:8]
    s2 = uuid.uuid4().hex[:8]
    t1 = _create_tenant_with_dataset(tmp_path, monkeypatch, s1)
    t2 = _create_tenant_with_dataset(tmp_path, monkeypatch, s2)
    yield t1, t2

    with SessionLocal() as db:
        for _, uid, oid, _, _ in (t1, t2):
            org = db.get(Organization, oid)
            if org is not None:
                db.delete(org)
            user = db.get(User, uid)
            if user is not None:
                db.delete(user)
        db.commit()


def test_job_idempotency_cross_tenant_and_concurrent_postgres(two_tenants, monkeypatch):
    (c1, u1, o1, p1, d1), (c2, u2, o2, p2, d2) = two_tenants

    class _DummyAsync:
        def __init__(self, tid: str):
            self.id = tid

    dispatched: list[str] = []
    monkeypatch.setattr(
        jobs_api.run_synthesis_job,
        "delay",
        lambda jid: (dispatched.append(jid), _DummyAsync(f"task-{jid[:8]}"))[1],
    )
    monkeypatch.setattr(
        jobs_api.run_evaluation_job,
        "delay",
        lambda jid: (dispatched.append(jid), _DummyAsync(f"eval-{jid[:8]}"))[1],
    )

    body1 = {
        "dataset_id": str(d1),
        "version_number": 1,
        "organization_id": str(o1),
        "algorithm": "gaussian_copula",
        "num_rows": 20,
        "random_seed": 7,
    }
    key = f"idem-{uuid.uuid4().hex}"

    # 1. First submission -> 202 and ownership metadata populated
    r1 = c1.post("/api/v1/jobs/synthesis", headers={"Idempotency-Key": key}, json=body1)
    assert r1.status_code == 202
    job_id = r1.json()["job_id"]
    assert len(dispatched) == 1

    r_status = c1.get(f"/api/v1/jobs/{job_id}")
    assert r_status.status_code == 200
    st = r_status.json()
    assert st["user_id"] == str(u1)
    assert st["project_id"] == str(p1)
    assert st["progress"] == 0
    assert st["current_stage"] == "queued"
    assert st["retry_count"] == 0
    assert st["idempotency_key"] == key

    # 2. Duplicate submission with same key and payload -> returns same job_id without re-enqueuing
    r2 = c1.post("/api/v1/jobs/synthesis", headers={"Idempotency-Key": key}, json=body1)
    assert r2.status_code == 202
    assert r2.json()["job_id"] == job_id
    assert len(dispatched) == 1

    # 3. Same key with different payload -> 409 Conflict
    r_conflict = c1.post(
        "/api/v1/jobs/synthesis",
        headers={"Idempotency-Key": key},
        json={**body1, "num_rows": 30},
    )
    assert r_conflict.status_code == 409

    # 4. Different organization using identical key -> succeeds independently
    body2 = {
        "dataset_id": str(d2),
        "version_number": 1,
        "organization_id": str(o2),
        "algorithm": "gaussian_copula",
        "num_rows": 20,
        "random_seed": 7,
    }
    r_other_org = c2.post(
        "/api/v1/jobs/synthesis", headers={"Idempotency-Key": key}, json=body2
    )
    assert r_other_org.status_code == 202
    assert r_other_org.json()["job_id"] != job_id

    # 5. Requests without Idempotency-Key create distinct jobs
    r_nokey_a = c1.post("/api/v1/jobs/synthesis", json=body1)
    r_nokey_b = c1.post("/api/v1/jobs/synthesis", json=body1)
    assert r_nokey_a.status_code == 202
    assert r_nokey_b.status_code == 202
    assert r_nokey_a.json()["job_id"] != r_nokey_b.json()["job_id"]

    # 6. Cross-tenant isolation & unauthorized access
    assert TestClient(app).get(f"/api/v1/jobs/{job_id}").status_code == 401
    assert c2.get(f"/api/v1/jobs/{job_id}").status_code == 403
    list_c2 = c2.get("/api/v1/jobs").json()
    assert all(j["job_id"] != job_id for j in list_c2)

    # 7. Concurrent duplicate requests against real PostgreSQL -> single BackgroundJob row
    conc_key = f"conc-{uuid.uuid4().hex}"
    headers_t1 = dict(c1.headers)
    barrier = threading.Barrier(2)

    def _submit_concurrent():
        local_client = TestClient(app)
        local_client.headers.update(headers_t1)
        barrier.wait(timeout=5)
        return local_client.post(
            "/api/v1/jobs/synthesis",
            headers={"Idempotency-Key": conc_key},
            json=body1,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_submit_concurrent)
        f2 = pool.submit(_submit_concurrent)
        resp1, resp2 = f1.result(timeout=15), f2.result(timeout=15)

    assert resp1.status_code == 202
    assert resp2.status_code == 202
    assert resp1.json()["job_id"] == resp2.json()["job_id"]

    with SessionLocal() as db:
        rows = db.scalars(
            select(BackgroundJob).where(
                BackgroundJob.organization_id == o1,
                BackgroundJob.idempotency_key == conc_key,
            )
        ).all()
        assert len(rows) == 1

    # 8. Evaluation job idempotency (after executing syn job)
    syn_res = run_synthesis_job.apply(args=[job_id]).get()
    syn_run_id = syn_res["synthesis_run_id"]
    eval_key = f"eval-idem-{uuid.uuid4().hex}"
    eval_body = {
        "synthesis_run_id": syn_run_id,
        "evaluation_type": "fidelity",
        "organization_id": str(o1),
        "configuration": {},
    }
    e1 = c1.post(
        "/api/v1/jobs/evaluation", headers={"Idempotency-Key": eval_key}, json=eval_body
    )
    e2 = c1.post(
        "/api/v1/jobs/evaluation", headers={"Idempotency-Key": eval_key}, json=eval_body
    )
    e_diff = c1.post(
        "/api/v1/jobs/evaluation",
        headers={"Idempotency-Key": eval_key},
        json={**eval_body, "evaluation_type": "privacy"},
    )
    assert e1.status_code == 202
    assert e2.status_code == 202
    assert e1.json()["job_id"] == e2.json()["job_id"]
    assert e_diff.status_code == 409

    # Completed evaluation job redelivery returns cached summary
    eval_job_id = e1.json()["job_id"]
    ev_out = run_evaluation_job.apply(args=[eval_job_id]).get()
    ev_out_again = run_evaluation_job.apply(args=[eval_job_id]).get()
    assert ev_out == ev_out_again


def test_progress_tracking_validation_and_failure_preservation(two_tenants, monkeypatch):
    (c1, _, o1, _, d1), _ = two_tenants
    monkeypatch.setattr(
        jobs_api.run_synthesis_job,
        "delay",
        lambda jid: type("R", (), {"id": f"t-{jid[:8]}"})(),
    )
    r = c1.post(
        "/api/v1/jobs/synthesis",
        json={
            "dataset_id": str(d1),
            "version_number": 1,
            "organization_id": str(o1),
            "algorithm": "gaussian_copula",
            "num_rows": 15,
        },
    )
    assert r.status_code == 202
    job_id = uuid.UUID(r.json()["job_id"])

    with SessionLocal() as db:
        job = claim_queued_job(db, job_id, retry_count=1)
        assert job is not None
        assert job.retry_count == 1
        assert job.current_stage == "loading_dataset"

        with pytest.raises(ValueError, match="between 0 and 100"):
            update_job_progress(db, job_id, -1, "bad")
        with pytest.raises(ValueError, match="between 0 and 100"):
            update_job_progress(db, job_id, 101, "bad")

        updated = update_job_progress(db, job_id, 45, "training")
        assert updated.progress == 45
        assert updated.current_stage == "training"

        with pytest.raises(ValueError, match="backwards"):
            update_job_progress(db, job_id, 20, "preprocessing")

        mark_job_failed(db, job_id, RuntimeError("boom"))
        failed = db.get(BackgroundJob, job_id)
        assert failed is not None
        assert failed.status == "failed"
        assert failed.progress == 45
        assert failed.current_stage == "training"
