import time
import uuid

from fastapi.testclient import TestClient

from app.api.v1 import datasets as datasets_api
from app.api.v1 import jobs as jobs_api
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import Organization, User
from app.services.dataset import manager as dataset_manager
from app.storage.local import LocalStorage
from tests.auth_helpers import authenticate_test_client


def test_background_job_queue_throughput(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PATH", str(tmp_path))
    temp_storage = LocalStorage()
    monkeypatch.setattr(dataset_manager, "storage", temp_storage)
    monkeypatch.setattr(datasets_api, "storage", temp_storage)
    monkeypatch.setattr(jobs_api, "storage", temp_storage)

    class DummyAsyncResult:
        def __init__(self, tid: str):
            self.id = tid

    monkeypatch.setattr(
        jobs_api.run_synthesis_job,
        "delay",
        lambda job_id: DummyAsyncResult(f"bench-{job_id[:8]}"),
    )

    client = TestClient(app)
    suffix = uuid.uuid4().hex[:8]
    uid = authenticate_test_client(client, f"jperf_{suffix}@synthforge.dev", "JobPerf")
    org_id = uuid.UUID(client.post("/api/v1/organizations/", json={"name": f"JPerfOrg {suffix}"}).json()["id"])
    proj_id = client.post(
        f"/api/v1/organizations/{org_id}/projects/",
        json={"name": f"JPerfProj {suffix}"},
    ).json()["id"]
    ds_id = client.post(
        f"/api/v1/projects/{proj_id}/datasets",
        files={"file": ("j.csv", b"a,b\n1,2\n3,4\n5,6\n7,8\n", "text/csv")},
    ).json()["id"]

    try:
        for batch in (5, 10, 20):
            t0 = time.perf_counter()
            for _ in range(batch):
                r = client.post(
                    "/api/v1/jobs/synthesis",
                    json={
                        "dataset_id": ds_id,
                        "version_number": 1,
                        "algorithm": "gaussian_copula",
                        "num_rows": 10,
                    },
                )
                assert r.status_code == 202
            elapsed = time.perf_counter() - t0
            print(f"\n[PERF] Job Submission batch={batch}: {elapsed:.3f}s ({batch / elapsed:.1f} jobs/s)")
    finally:
        with SessionLocal() as db:
            o = db.get(Organization, org_id)
            if o is not None:
                db.delete(o)
            u = db.get(User, uid)
            if u is not None:
                db.delete(u)
            db.commit()
