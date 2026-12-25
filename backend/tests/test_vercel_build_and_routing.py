import importlib.util
import json
from pathlib import Path
import sys
import uuid

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

_INDEX_SPEC = importlib.util.spec_from_file_location(
    "vercel_api_index", REPO_ROOT / "api" / "index.py"
)
assert _INDEX_SPEC is not None and _INDEX_SPEC.loader is not None
_INDEX_MOD = importlib.util.module_from_spec(_INDEX_SPEC)
_INDEX_SPEC.loader.exec_module(_INDEX_MOD)
vercel_app = _INDEX_MOD.app

from app.core.config import settings
from app.main import app as main_app


def test_vercel_config_and_entrypoint_expose_single_fastapi_app():
    assert getattr(vercel_app, "_app", vercel_app) is main_app

    cfg = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert cfg["framework"] == "nextjs"
    assert cfg["outputDirectory"] == "frontend/.next"
    py_cfg = cfg["functions"]["api/index.py"]
    assert py_cfg["maxDuration"] <= 300
    assert py_cfg["memory"] <= 2048
    for excluded in (".env*", "frontend/**", "backend/tests/**", "backend/venv/**", "ml_engine/venv/**", "storage/**"):
        assert excluded in py_cfg["excludeFiles"]

    rewrites = cfg["rewrites"]
    assert any(
        r["source"] == "/api/v1/:path*" and r["destination"] == "/api/index.py"
        for r in rewrites
    )

    reqs = (REPO_ROOT / "requirements.txt").read_text(encoding="utf-8")
    for forbidden in ("torch", "opacus", "ctgan", "pyarrow", "mlflow", "langgraph", "celery"):
        assert forbidden not in reqs.lower()


def test_vercel_entrypoint_same_origin_auth_cookies_and_csrf(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    client = TestClient(vercel_app, base_url="http://localhost:3000")

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"

    email = f"vc_{uuid.uuid4().hex[:6]}@example.com"
    pw = "StrongVercelPass123!"
    assert client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": pw, "display_name": "Vercel User"},
    ).status_code == 201

    login = client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200
    set_cookie = login.headers.get("set-cookie", "")
    assert "HttpOnly" in set_cookie
    assert "samesite=lax" in set_cookie.lower()

    # Cookie-authenticated POST without Origin/Referer is rejected by CSRFMiddleware (403)
    csrf_fail = client.post("/api/v1/organizations/", json={"name": "Blocked Org"})
    assert csrf_fail.status_code == 403

    # Cookie-authenticated POST with same-origin Origin + X-Requested-With succeeds (201)
    csrf_ok = client.post(
        "/api/v1/organizations/",
        json={"name": "Allowed Vercel Org"},
        headers={
            "Origin": "http://localhost:3000",
            "X-Requested-With": "XMLHttpRequest",
        },
    )
    assert csrf_ok.status_code == 201
    org_id = csrf_ok.json()["id"]

    proj = client.post(
        f"/api/v1/organizations/{org_id}/projects",
        json={"name": "Vercel Demo Project"},
        headers={
            "Origin": "http://localhost:3000",
            "X-Requested-With": "XMLHttpRequest",
        },
    )
    assert proj.status_code == 201

    # Collection routes without trailing slash must not 307-redirect
    for path in (
        "/api/v1/users",
        "/api/v1/users/",
        "/api/v1/users?path=users",
        "/api/v1/organizations",
        f"/api/v1/organizations/{org_id}/projects",
    ):
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code == 200, f"{path} -> {resp.status_code}"

    # Unauthenticated /api/v1/users?path=users must return 401 without 307
    unauth = TestClient(vercel_app, base_url="http://localhost:3000").get(
        "/api/v1/users?path=users", follow_redirects=False
    )
    assert unauth.status_code == 401

    # Organization isolation: a second user in no shared org is not visible to user 1
    client2 = TestClient(vercel_app, base_url="http://localhost:3000")
    email2 = f"vc2_{uuid.uuid4().hex[:6]}@example.com"
    assert client2.post(
        "/api/v1/auth/register",
        json={"email": email2, "password": pw, "display_name": "Other User"},
    ).status_code == 201
    visible_emails = {u["email"] for u in client.get("/api/v1/users").json()}
    assert email in visible_emails
    assert email2 not in visible_emails
