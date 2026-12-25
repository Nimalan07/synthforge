import io
import time
import uuid

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy.orm import Session

from app.core.config import settings
from app.main import app
from app.storage import factory as storage_factory
from app.storage.supabase import SupabaseStorage


def _register_and_login(client: TestClient, email: str, password: str = "StrongPass123!") -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": email.split("@")[0]},
    )
    assert reg.status_code == 201
    login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _make_in_memory_supabase(store: dict[str, bytes], stats: dict[str, int], secret: str):
    def handler(request: httpx.Request) -> httpx.Response:
        prefix = "/storage/v1/object/synthforge-artifacts/"
        assert request.url.path.startswith(prefix)
        key = request.url.path[len(prefix):]

        if request.method == "POST":
            stats["uploads"] += 1
            store[key] = request.content
            return httpx.Response(200, json={"Key": f"synthforge-artifacts/{key}"})
        if request.method == "GET":
            stats["downloads"] += 1
            if key not in store:
                return httpx.Response(404, json={"error": "not_found"})
            return httpx.Response(200, content=store[key])
        if request.method == "HEAD":
            stats["heads"] += 1
            return httpx.Response(200 if key in store else 404)
        if request.method == "DELETE":
            stats["deletes"] += 1
            if key not in store:
                return httpx.Response(400, json={"statusCode": "404", "error": "not_found"})
            del store[key]
            return httpx.Response(200, json={"message": "Deleted"})
        return httpx.Response(405)

    http_client = httpx.Client(transport=httpx.MockTransport(handler), timeout=5.0)
    adapter = SupabaseStorage(
        supabase_url="https://demo-project.supabase.co",
        service_role_key=secret,
        bucket="synthforge-artifacts",
        timeout_seconds=5.0,
        client=http_client,
    )
    return adapter, http_client


def _sample_csv_bytes(rows: int = 40) -> bytes:
    buf = io.StringIO()
    buf.write("age,income,city,approved\n")
    cities = ["NY", "SF", "LA", "CHI"]
    for i in range(rows):
        age = 22 + (i % 40)
        income = 40000 + (i * 1200)
        city = cities[i % len(cities)]
        approved = 1 if (i % 2 == 0) else 0
        buf.write(f"{age},{income},{city},{approved}\n")
    return buf.getvalue().encode("utf-8")


def test_supabase_e2e_workflows_and_tenant_isolation(monkeypatch):
    store: dict[str, bytes] = {}
    stats = {"uploads": 0, "downloads": 0, "heads": 0, "deletes": 0}
    secret = "sb-service-role-secret-e2e-xyz"
    adapter, http_client = _make_in_memory_supabase(store, stats, secret)

    monkeypatch.setattr(settings, "DEMO_MODE", True)
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://demo-project.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", secret)
    monkeypatch.setattr(settings, "SUPABASE_STORAGE_BUCKET", "synthforge-artifacts")
    monkeypatch.setattr(storage_factory, "get_storage_backend", lambda: adapter)

    client = TestClient(app)
    try:
        h1 = _register_and_login(client, f"owner_{uuid.uuid4().hex[:6]}@example.com")
        h2 = _register_and_login(client, f"other_{uuid.uuid4().hex[:6]}@example.com")

        org = client.post("/api/v1/organizations/", json={"name": "SB Org"}, headers=h1)
        assert org.status_code == 201
        proj = client.post(
            f"/api/v1/organizations/{org.json()['id']}/projects",
            json={"name": "SB Proj"},
            headers=h1,
        )
        assert proj.status_code == 201
        project_id = proj.json()["id"]

        t0 = time.perf_counter()
        up = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            files={"file": ("demo.csv", _sample_csv_bytes(40), "text/csv")},
            headers=h1,
        )
        upload_ms = (time.perf_counter() - t0) * 1000.0
        assert up.status_code == 201
        dataset_id = up.json()["id"]
        assert "storage_key" not in up.json()
        assert len(store) == 1
        assert next(iter(store)).startswith("datasets/")
        assert secret not in up.text
        assert "supabase.co" not in up.text

        # Download dataset via Supabase
        t1 = time.perf_counter()
        dl = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/download", headers=h1)
        download_ms = (time.perf_counter() - t1) * 1000.0
        assert dl.status_code == 200
        assert dl.content.startswith(b"age,income,city,approved")

        # Cross-org user blocked (403)
        assert client.get(f"/api/v1/datasets/{dataset_id}/versions/1/download", headers=h2).status_code == 403
        assert client.get(f"/api/v1/datasets/{dataset_id}", headers=h2).status_code == 403
        assert client.post(
            f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
            json={"algorithm": "gaussian_copula", "num_rows": 30, "output_format": "csv"},
            headers=h2,
        ).status_code == 403

        # Unauthenticated blocked (401) using a fresh cookie-free client
        assert TestClient(app).get(f"/api/v1/datasets/{dataset_id}/versions/1/download").status_code == 401

        # Profile
        prof = client.post(f"/api/v1/datasets/{dataset_id}/versions/1/profile", headers=h1)
        assert prof.status_code == 201

        # Preprocess
        prep = client.post(
            f"/api/v1/datasets/{dataset_id}/versions/1/preprocess",
            json={"output_format": "csv"},
            headers=h1,
        )
        assert prep.status_code == 201
        prep_id = prep.json()["id"]
        assert client.get(f"/api/v1/preprocessing-runs/{prep_id}/download", headers=h1).status_code == 200
        assert client.get(f"/api/v1/preprocessing-runs/{prep_id}/download", headers=h2).status_code == 403

        # Gaussian Copula synthesis
        syn = client.post(
            f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
            json={"algorithm": "gaussian_copula", "num_rows": 30, "output_format": "csv"},
            headers=h1,
        )
        assert syn.status_code == 201
        syn_id = syn.json()["id"]
        assert "artifact_key" not in syn.json()
        assert any(k.startswith(f"synthetic/{syn_id}/") for k in store)

        assert client.get(f"/api/v1/synthesis-runs/{syn_id}/download", headers=h1).status_code == 200
        assert client.get(f"/api/v1/synthesis-runs/{syn_id}/download", headers=h2).status_code == 403

        # Fidelity, Utility v3, Privacy evaluations
        ev = client.post(f"/api/v1/synthesis-runs/{syn_id}/evaluate", headers=h1)
        assert ev.status_code == 201

        util = client.post(
            f"/api/v1/synthesis-runs/{syn_id}/evaluate-utility",
            json={"target_column": "approved", "task_type": "classification"},
            headers=h1,
        )
        assert util.status_code == 201

        priv = client.post(
            f"/api/v1/synthesis-runs/{syn_id}/evaluate-privacy",
            json={"sensitive_columns": ["income"], "quasi_identifier_columns": ["age", "city"]},
            headers=h1,
        )
        assert priv.status_code == 201

        assert stats["uploads"] == 3  # dataset + preprocessed + synthetic
        assert stats["downloads"] >= 7
        assert upload_ms >= 0.0 and download_ms >= 0.0
        print(
            f"SUPABASE_PERF_STATS: uploads={stats['uploads']} downloads={stats['downloads']} "
            f"heads={stats['heads']} upload_ms={upload_ms:.2f} download_ms={download_ms:.2f}"
        )
    finally:
        http_client.close()


def test_supabase_missing_object_and_rollback_orphan_cleanup(monkeypatch):
    store: dict[str, bytes] = {}
    stats = {"uploads": 0, "downloads": 0, "heads": 0, "deletes": 0}
    secret = "sb-service-role-secret-rollback-xyz"
    adapter, http_client = _make_in_memory_supabase(store, stats, secret)

    monkeypatch.setattr(settings, "STORAGE_BACKEND", "supabase")
    monkeypatch.setattr(storage_factory, "get_storage_backend", lambda: adapter)

    client = TestClient(app)
    try:
        h1 = _register_and_login(client, f"rb_{uuid.uuid4().hex[:6]}@example.com")
        org = client.post("/api/v1/organizations/", json={"name": "RB Org"}, headers=h1)
        proj = client.post(
            f"/api/v1/organizations/{org.json()['id']}/projects",
            json={"name": "RB Proj"},
            headers=h1,
        )
        project_id = proj.json()["id"]

        # Simulate DB commit failure after remote upload -> compensating delete removes orphan
        orig_commit = Session.commit
        fail_next = {"armed": True}

        def _failing_commit(self):
            if fail_next["armed"]:
                fail_next["armed"] = False
                raise RuntimeError("simulated DB commit failure")
            return orig_commit(self)

        monkeypatch.setattr(Session, "commit", _failing_commit)
        with pytest.raises(RuntimeError, match="simulated DB commit failure"):
            client.post(
                f"/api/v1/projects/{project_id}/datasets",
                files={"file": ("rb.csv", _sample_csv_bytes(10), "text/csv")},
                headers=h1,
            )
        assert stats["uploads"] == 1
        assert stats["deletes"] == 1
        assert len(store) == 0

        # Normal upload succeeds, then remove object remotely -> download returns 404
        up = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            files={"file": ("ok.csv", _sample_csv_bytes(10), "text/csv")},
            headers=h1,
        )
        assert up.status_code == 201
        dataset_id = up.json()["id"]
        store.clear()
        dl_missing = client.get(f"/api/v1/datasets/{dataset_id}/versions/1/download", headers=h1)
        assert dl_missing.status_code == 404
    finally:
        http_client.close()


def test_supabase_delete_failure_after_rollback_logs_safely_without_masking(monkeypatch, caplog):
    secret = "sb-service-role-secret-never-log"

    class _FailingDeleteStorage:
        def delete(self, _key: str) -> None:
            raise RuntimeError(f"remote delete failed with {secret}")

    with caplog.at_level("WARNING"):
        storage_factory.safe_delete_storage(
            _FailingDeleteStorage(),
            "datasets/orphan.csv",
            context="test_rollback",
        )
    assert "Compensating storage delete failed after rollback" in caplog.text
    assert secret not in caplog.text
