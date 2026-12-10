import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api.v1 import datasets as datasets_api
from app.api.v1 import jobs as jobs_api
from app.api.v1 import mlops as mlops_api
from app.core.config import settings
from app.core.database import SessionLocal, get_db
from app.main import app
from app.models import (
    BackgroundJob,
    Dataset,
    DatasetVersion,
    Organization,
    OrganizationMember,
    Project,
    User,
)
from app.services import synthesis_service
from app.services.copilot import graph as copilot_graph_module
from app.services.dataset import manager as dataset_manager
from app.services.mlflow_tracking import tracking_service
from app.storage.local import LocalStorage
from app.workers.tasks._helpers import claim_queued_job, recover_stale_running_jobs
from tests.auth_helpers import authenticate_test_client


def test_postgresql_failure_returns_controlled_503_without_sql_leak():
    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("FATAL: password authentication failed"))

        def get(self, *args, **kwargs):
            raise OperationalError("SELECT * FROM users", {}, Exception("connection refused"))

        def scalars(self, *args, **kwargs):
            raise OperationalError("SELECT * FROM organizations", {}, Exception("connection refused"))

        def scalar(self, *args, **kwargs):
            raise OperationalError("SELECT * FROM users", {}, Exception("connection refused"))

    def override_get_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app, raise_server_exceptions=False)
        r_health = client.get("/api/v1/health/database")
        assert r_health.status_code == 503
        assert "password" not in r_health.text.lower()
        assert "select" not in r_health.text.lower()

        # Auth endpoint hitting broken DB also returns controlled 503 without SQL leak
        r_login = client.post(
            "/api/v1/auth/login",
            json={"email": "x@synthforge.dev", "password": "secret"},
        )
        assert r_login.status_code == 503
        assert "SELECT" not in r_login.text
        assert "connection refused" not in r_login.text
    finally:
        app.dependency_overrides.clear()


def test_mlflow_outage_does_not_corrupt_synthesis(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(synthesis_service, "storage", temp_storage)

    # Simulate MLflow server completely unreachable
    def broken_mlflow_client():
        raise ConnectionError("MLflow tracking server down")

    monkeypatch.setattr(tracking_service, "get_mlflow_client", broken_mlflow_client)

    client = TestClient(app)
    suffix = uuid.uuid4().hex[:8]
    user_id = authenticate_test_client(client, f"res_{suffix}@synthforge.dev", "Resilience")
    r_org = client.post("/api/v1/organizations/", json={"name": f"ResOrg {suffix}"})
    org_id = uuid.UUID(r_org.json()["id"])

    try:
        r_proj = client.post(
            f"/api/v1/organizations/{org_id}/projects/",
            json={"name": f"ResProj {suffix}"},
        )
        proj_id = r_proj.json()["id"]

        csv_bytes = b"age,income,dept\n22,35000,IT\n35,62000,HR\n44,81000,IT\n29,48000,HR\n"
        r_ds = client.post(
            f"/api/v1/projects/{proj_id}/datasets",
            files={"file": ("res.csv", csv_bytes, "text/csv")},
        )
        assert r_ds.status_code == 201
        ds_id = r_ds.json()["id"]

        r_syn = client.post(
            f"/api/v1/datasets/{ds_id}/versions/1/synthesize",
            json={"algorithm": "gaussian_copula", "num_rows": 10},
        )
        assert r_syn.status_code == 201, r_syn.text
        assert r_syn.json()["status"] == "succeeded"
        assert r_syn.json()["generated_rows"] == 10
    finally:
        with SessionLocal() as db:
            o = db.get(Organization, org_id)
            if o is not None:
                db.delete(o)
            u = db.get(User, user_id)
            if u is not None:
                db.delete(u)
            db.commit()


def test_worker_crash_recovery_and_stale_running_job_cleanup():
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        u = User(email=f"crash_{suffix}@synthforge.dev", display_name="Crash")
        db.add(u)
        db.flush()
        org = Organization(name=f"CrashOrg {suffix}", created_by_user_id=u.id)
        db.add(org)
        db.flush()
        proj = Project(organization_id=org.id, name=f"CrashProj {suffix}")
        db.add(proj)
        db.flush()
        ds = Dataset(
            project_id=proj.id,
            name="CrashDS",
            original_filename="c.csv",
            storage_key=f"datasets/crash_{suffix}.csv",
            file_format="csv",
            file_size_bytes=64,
            row_count=10,
            column_count=2,
        )
        db.add(ds)
        db.flush()
        ver = DatasetVersion(
            dataset_id=ds.id,
            version_number=1,
            original_filename="c.csv",
            storage_key=f"datasets/crash_v1_{suffix}.csv",
            file_format="csv",
            file_size_bytes=64,
            sha256_hash="9" * 64,
            row_count=10,
            column_count=2,
        )
        db.add(ver)
        db.flush()

        # 1. Job stranded in 'running' (worker crashed before completing)
        stranded_job = BackgroundJob(
            job_type="synthesis",
            status="running",
            organization_id=org.id,
            dataset_id=ds.id,
            dataset_version_id=ver.id,
            started_at=datetime.now(timezone.utc) - timedelta(hours=2),
        )
        redelivered_job = BackgroundJob(
            job_type="synthesis",
            status="running",
            organization_id=org.id,
            dataset_id=ds.id,
            dataset_version_id=ver.id,
            started_at=datetime.now(timezone.utc),
        )
        db.add_all([stranded_job, redelivered_job])
        db.commit()

        # Normal duplicate delivery does NOT reclaim a running job
        assert claim_queued_job(db, redelivered_job.id, allow_redelivered_recovery=False) is None
        # Redelivered task CAN reclaim a running job when worker was lost
        reclaimed = claim_queued_job(db, redelivered_job.id, allow_redelivered_recovery=True)
        assert reclaimed is not None and reclaimed.status == "running"

        # Stale running job sweep marks old stranded job as failed
        recovered_count = recover_stale_running_jobs(db, stale_after_seconds=1800)
        assert recovered_count >= 1
        db.refresh(stranded_job)
        assert stranded_job.status == "failed"
        assert "Worker lost" in (stranded_job.error_message or "")

        db.delete(org)
        db.delete(u)
        db.commit()


def test_prometheus_grafana_ollama_outages_do_not_break_core_apis(monkeypatch):
    client = TestClient(app)
    monkeypatch.setattr(mlops_api, "_check_http", lambda url, timeout=0.6: False)

    suffix = uuid.uuid4().hex[:8]
    uid = authenticate_test_client(client, f"oll_{suffix}@synthforge.dev", "OllamaOut")
    with SessionLocal() as db:
        org = Organization(name=f"InfraOrg {suffix}", created_by_user_id=uid)
        db.add(org)
        db.flush()
        db.add(OrganizationMember(organization_id=org.id, user_id=uid, role="owner"))
        db.commit()
        org_id = org.id

    r_status = client.get("/api/v1/mlops/status")
    assert r_status.status_code == 200
    data = r_status.json()
    assert data["api"] == "healthy"
    assert data["prometheus"] == "unreachable"
    assert data["grafana"] == "unreachable"
    assert data["mlflow"] == "unreachable"

    r_metrics = client.get("/metrics")
    assert r_metrics.status_code == 200

    # Ollama offline -> Copilot returns controlled 503
    try:
        monkeypatch.setattr(
            copilot_graph_module,
            "llm",
            SimpleNamespace(invoke=lambda msgs: (_ for _ in ()).throw(ConnectionError("Ollama down"))),
        )
        r_cop = client.post("/api/v1/copilot/chat", json={"question": "What is TSTR?"})
        assert r_cop.status_code == 503
    finally:
        with SessionLocal() as db:
            org = db.get(Organization, org_id)
            if org is not None:
                db.delete(org)
                db.flush()
            u = db.get(User, uid)
            if u is not None:
                db.delete(u)
            db.commit()
