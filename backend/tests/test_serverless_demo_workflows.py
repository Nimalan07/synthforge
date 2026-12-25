import io
import uuid

from fastapi.testclient import TestClient
import httpx
import pytest

from app.core.config import Settings, settings
from app.core.demo import ensure_feature_enabled_in_demo
from app.main import app
from app.storage import factory as storage_factory
from app.storage.supabase import SupabaseStorage


def _prod_demo_kwargs(**overrides):
    base = {
        "_env_file": None,
        "APP_ENV": "production",
        "DEMO_MODE": True,
        "STORAGE_BACKEND": "supabase",
        "SUPABASE_URL": "https://demo-project.supabase.co",
        "SUPABASE_SERVICE_ROLE_KEY": "sb-secret-role-key-demo",
        "SUPABASE_STORAGE_BUCKET": "synthforge-artifacts",
        "JWT_SECRET_KEY": "A" * 32,
        "DATABASE_URL": "postgresql+psycopg://u:StrongProdPw!@ep-pooler.neon.tech:5432/synthforge",
        "REDIS_URL": "rediss://default:StrongRedisPw!@demo.upstash.io:6379/0",
        "ALLOWED_HOSTS": ["demo.synthforge.app"],
        "ALLOWED_ORIGINS": ["https://demo.synthforge.app"],
        "TRUSTED_PROXY_CIDRS": ["10.0.0.0/8"],
        "METRICS_AUTH_TOKEN": "metrics_demo_token_12345",
    }
    base.update(overrides)
    return base


def _register_and_login(client: TestClient, email: str) -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123!", "display_name": "Demo User"},
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPass123!"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _make_mock_supabase(store: dict[str, bytes]):
    def handler(request: httpx.Request) -> httpx.Response:
        prefix = "/storage/v1/object/synthforge-artifacts/"
        key = request.url.path[len(prefix):]
        if request.method == "POST":
            store[key] = request.content
            return httpx.Response(200, json={"Key": f"synthforge-artifacts/{key}"})
        if request.method == "GET":
            if key not in store:
                return httpx.Response(404, json={"error": "not_found"})
            return httpx.Response(200, content=store[key])
        if request.method == "HEAD":
            return httpx.Response(200 if key in store else 404)
        if request.method == "DELETE":
            store.pop(key, None)
            return httpx.Response(200, json={"message": "Deleted"})
        return httpx.Response(405)

    http_client = httpx.Client(transport=httpx.MockTransport(handler), timeout=5.0)
    return SupabaseStorage(
        supabase_url="https://demo-project.supabase.co",
        service_role_key="sb-secret-role-key-demo",
        bucket="synthforge-artifacts",
        timeout_seconds=5.0,
        client=http_client,
    ), http_client


def _csv_bytes(rows: int = 30, cols: int = 4) -> bytes:
    buf = io.StringIO()
    headers = ["age", "income", "city", "approved"] + [f"f{i}" for i in range(max(0, cols - 4))]
    buf.write(",".join(headers[:cols]) + "\n")
    for i in range(rows):
        base = [str(22 + (i % 35)), str(35000 + i * 500), ["NY", "SF", "LA"][i % 3], str(i % 2)]
        extra = [str(i + j) for j in range(max(0, cols - 4))]
        buf.write(",".join((base + extra)[:cols]) + "\n")
    return buf.getvalue().encode("utf-8")


def test_prod_demo_settings_allow_no_mlflow_celery_while_keeping_security_validation():
    s = Settings(**_prod_demo_kwargs())
    assert s.DEMO_MODE is True
    assert s.DEMO_MAX_UPLOAD_SIZE_MB == 3
    assert s.DEMO_MAX_DATASET_ROWS == 10_000
    assert s.DEMO_MAX_DATASET_COLUMNS == 50
    assert s.DEMO_MAX_SYNTHESIS_ROWS == 10_000
    assert s.DEMO_MAX_UTILITY_SPLITS == 3

    # Security validation still enforced in APP_ENV=production + DEMO_MODE=True
    with pytest.raises(ValueError):
        Settings(**_prod_demo_kwargs(JWT_SECRET_KEY="short"))
    with pytest.raises(ValueError):
        Settings(**_prod_demo_kwargs(REDIS_URL="redis://localhost:6379/0"))
    with pytest.raises(ValueError):
        Settings(**_prod_demo_kwargs(DEMO_MODE=False))  # missing MLflow/Celery in full prod


def test_demo_mode_blocks_unsupported_endpoints_with_501_and_preserves_auth(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    client = TestClient(app)
    headers = _register_and_login(client, f"demo501_{uuid.uuid4().hex[:6]}@example.com")
    fake_id = str(uuid.uuid4())

    # Unauthenticated requests still get 401 before 501
    assert TestClient(app).post("/api/v1/jobs/synthesis", json={}).status_code == 401
    assert TestClient(app).post("/api/v1/copilot/chat", json={"question": "hi"}).status_code == 401

    blocked_calls = [
        ("POST", "/api/v1/jobs/synthesis", {"dataset_id": fake_id, "version_number": 1, "algorithm": "gaussian_copula", "num_rows": 10}),
        ("POST", "/api/v1/jobs/dp-synthesis", {"dataset_id": fake_id, "version_number": 1, "num_rows": 10, "target_epsilon": 1.0}),
        ("POST", "/api/v1/jobs/evaluation", {"synthesis_run_id": fake_id, "evaluation_type": "fidelity"}),
        ("GET", "/api/v1/jobs", None),
        ("GET", f"/api/v1/jobs/{fake_id}", None),
        ("POST", f"/api/v1/datasets/{fake_id}/versions/1/synthesize-dp", {"num_rows": 10, "target_epsilon": 1.0}),
        ("GET", f"/api/v1/datasets/{fake_id}/versions/1/dp-budget", None),
        ("GET", "/api/v1/dp-runs", None),
        ("GET", f"/api/v1/dp-runs/{fake_id}", None),
        ("GET", f"/api/v1/dp-runs/{fake_id}/download", None),
        ("GET", "/api/v1/mlops/status", None),
        ("GET", "/api/v1/mlops/experiments", None),
        ("POST", "/api/v1/copilot/chat", {"question": "What happened?"}),
    ]
    for method, path, body in blocked_calls:
        resp = client.request(method, path, json=body, headers=headers)
        assert resp.status_code == 501, f"{method} {path} returned {resp.status_code}: {resp.text}"
        detail = resp.json()["detail"]
        assert detail["code"] == "demo_mode_unsupported"


def test_demo_mode_enforces_upload_row_col_algo_and_split_limits(monkeypatch):
    store: dict[str, bytes] = {}
    adapter, http_client = _make_mock_supabase(store)

    monkeypatch.setattr(settings, "DEMO_MODE", True)
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "supabase")
    monkeypatch.setattr(settings, "DEMO_MAX_UPLOAD_SIZE_MB", 1)
    monkeypatch.setattr(settings, "DEMO_MAX_DATASET_ROWS", 25)
    monkeypatch.setattr(settings, "DEMO_MAX_DATASET_COLUMNS", 6)
    monkeypatch.setattr(settings, "DEMO_MAX_SYNTHESIS_ROWS", 20)
    monkeypatch.setattr(settings, "DEMO_MAX_UTILITY_SPLITS", 2)
    monkeypatch.setattr(storage_factory, "get_storage_backend", lambda: adapter)

    client = TestClient(app)
    try:
        h = _register_and_login(client, f"lim_{uuid.uuid4().hex[:6]}@example.com")
        org = client.post("/api/v1/organizations/", json={"name": "Lim Org"}, headers=h)
        proj = client.post(
            f"/api/v1/organizations/{org.json()['id']}/projects",
            json={"name": "Lim Proj"},
            headers=h,
        )
        project_id = proj.json()["id"]

        # Parquet rejected (501)
        r_pq = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            files={"file": ("data.parquet", b"PAR1dummy", "application/octet-stream")},
            headers=h,
        )
        assert r_pq.status_code == 501

        # Oversized upload (> 1 MB) rejected (413)
        r_big = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            files={"file": ("big.csv", b"a,b\n" + b"1,2\n" * 300_000, "text/csv")},
            headers=h,
        )
        assert r_big.status_code == 413

        # Excessive rows (> 25) rejected (413)
        r_rows = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            files={"file": ("rows.csv", _csv_bytes(rows=30, cols=4), "text/csv")},
            headers=h,
        )
        assert r_rows.status_code == 413

        # Excessive columns (> 6) rejected (422)
        r_cols = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            files={"file": ("cols.csv", _csv_bytes(rows=10, cols=8), "text/csv")},
            headers=h,
        )
        assert r_cols.status_code == 422

        # Valid upload within limits succeeds (201)
        up = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            files={"file": ("ok.csv", _csv_bytes(rows=24, cols=4), "text/csv")},
            headers=h,
        )
        assert up.status_code == 201
        dataset_id = up.json()["id"]

        # CTGAN & TVAE return 501
        for algo in ("ctgan", "tvae"):
            r_algo = client.post(
                f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
                json={"algorithm": algo, "num_rows": 10, "output_format": "csv"},
                headers=h,
            )
            assert r_algo.status_code == 501

        # Parquet synthesis output returns 501
        r_syn_pq = client.post(
            f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
            json={"algorithm": "gaussian_copula", "num_rows": 10, "output_format": "parquet"},
            headers=h,
        )
        assert r_syn_pq.status_code == 501

        # Excessive synthetic rows (> 20) rejected (422)
        r_syn_rows = client.post(
            f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
            json={"algorithm": "gaussian_copula", "num_rows": 25, "output_format": "csv"},
            headers=h,
        )
        assert r_syn_rows.status_code == 422

        # Valid Gaussian Copula synthesis succeeds synchronously (201)
        syn = client.post(
            f"/api/v1/datasets/{dataset_id}/versions/1/synthesize",
            json={"algorithm": "gaussian_copula", "num_rows": 20, "output_format": "csv"},
            headers=h,
        )
        assert syn.status_code == 201
        syn_id = syn.json()["id"]

        # Excessive utility splits (> 2) rejected (422)
        r_splits = client.post(
            f"/api/v1/synthesis-runs/{syn_id}/evaluate-utility",
            json={"target_column": "approved", "task_type": "classification", "n_splits": 3},
            headers=h,
        )
        assert r_splits.status_code == 422
    finally:
        http_client.close()


def test_full_mode_does_not_block_demo_gated_features(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    ensure_feature_enabled_in_demo("CTGAN synthesis")
    ensure_feature_enabled_in_demo("Background synthesis jobs")
