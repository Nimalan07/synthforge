from types import SimpleNamespace
import uuid

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from app import main as main_module
from app.api.v1 import mlops as mlops_module
from app.core.config import Settings, settings
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.main import app
from app.models import Organization, OrganizationMember, User


# ---------------------------------------------------------------------------
# AUTH-007: MLOps status, Prometheus metrics, and health endpoints
# ---------------------------------------------------------------------------


def test_auth007_mlops_status_requires_admin_role(monkeypatch):
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        u_admin = User(email=f"mladm_{suffix}@synthforge.dev", display_name="Admin")
        u_member = User(email=f"mlmem_{suffix}@synthforge.dev", display_name="Member")
        db.add_all([u_admin, u_member])
        db.flush()

        org = Organization(name=f"MLOpsOrg {suffix}", created_by_user_id=u_admin.id)
        db.add(org)
        db.flush()
        db.add_all(
            [
                OrganizationMember(organization_id=org.id, user_id=u_admin.id, role="admin"),
                OrganizationMember(organization_id=org.id, user_id=u_member.id, role="member"),
            ]
        )
        db.commit()

        admin_id, admin_email = u_admin.id, u_admin.email
        member_id, member_email = u_member.id, u_member.email

    monkeypatch.setattr(mlops_module, "_check_http", lambda url, timeout=0.6: False)

    with TestClient(app) as client:
        # Unauthenticated -> 401
        assert client.get("/api/v1/mlops/status").status_code == 401

        # Non-admin member -> 403
        member_token = create_access_token(member_id, member_email)
        r_mem = client.get(
            "/api/v1/mlops/status",
            headers={"Authorization": f"Bearer {member_token}"},
        )
        assert r_mem.status_code == 403

        # Admin -> 200 with expected status payload and no secrets
        admin_token = create_access_token(admin_id, admin_email)
        r_adm = client.get(
            "/api/v1/mlops/status",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert r_adm.status_code == 200
        body = r_adm.json()
        assert body["api"] == "healthy"
        assert "database" in body
        assert "redis" in body
        assert "celery_workers" in body
        assert "JWT_SECRET_KEY" not in r_adm.text


def test_auth007_metrics_token_and_production_policy(monkeypatch):
    with TestClient(app) as client:
        # 1. Dedicated scrape token configured
        monkeypatch.setattr(settings, "METRICS_AUTH_TOKEN", "scrape-secret-token-123")
        assert client.get("/metrics").status_code == 401
        assert (
            client.get(
                "/metrics",
                headers={"Authorization": "Bearer wrong-token"},
            ).status_code
            == 403
        )
        r_ok = client.get(
            "/metrics",
            headers={"Authorization": "Bearer scrape-secret-token-123"},
        )
        assert r_ok.status_code == 200
        assert "synthforge_http_requests_total" in r_ok.text
        assert "scrape-secret-token-123" not in r_ok.text

        # 2. Production without scrape token fails closed (503) even on internal/loopback IPs
        monkeypatch.setattr(settings, "METRICS_AUTH_TOKEN", "")
        monkeypatch.setattr(settings, "APP_ENV", "production")
        assert client.get("/metrics").status_code == 503

        # 3. Development without scrape token remains accessible
        monkeypatch.setattr(settings, "APP_ENV", "development")
        assert client.get("/metrics").status_code == 200

        # 4. Liveness and minimal DB readiness remain reachable
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/health/database").status_code == 200


# ---------------------------------------------------------------------------
# AUTH-008: Security headers, TrustedHostMiddleware, CORS/CSRF alignment
# ---------------------------------------------------------------------------


def _assert_security_headers(headers) -> None:
    assert headers.get("x-content-type-options") == "nosniff"
    assert headers.get("x-frame-options") == "DENY"
    assert headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "camera=()" in (headers.get("permissions-policy") or "")
    assert headers.get("x-xss-protection") == "0"


def test_auth008_security_headers_and_trusted_host():
    with TestClient(app) as client:
        # Normal 200 response
        r_ok = client.get("/api/v1/health", headers={"Host": "localhost"})
        assert r_ok.status_code == 200
        _assert_security_headers(r_ok.headers)

        # Error 401 response
        r_err = client.get("/api/v1/auth/me", headers={"Host": "testserver"})
        assert r_err.status_code == 401
        _assert_security_headers(r_err.headers)

        # Untrusted Host rejected by TrustedHostMiddleware
        r_bad_host = client.get("/api/v1/health", headers={"Host": "evil.example"})
        assert r_bad_host.status_code == 400


def test_auth008_production_host_and_origin_validation():
    strong_secret = "x" * 32
    prod_origin = ["https://app.synthforge.io"]
    prod_metrics_token = "metrics-prod-token-123456"

    # Wildcard ALLOWED_HOSTS rejected in production
    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY=strong_secret,
            ALLOWED_HOSTS=["*"],
            ALLOWED_ORIGINS=prod_origin,
            METRICS_AUTH_TOKEN=prod_metrics_token,
        )

    # Empty ALLOWED_HOSTS rejected in production
    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY=strong_secret,
            ALLOWED_HOSTS=[],
            ALLOWED_ORIGINS=prod_origin,
            METRICS_AUTH_TOKEN=prod_metrics_token,
        )

    # Development-default ALLOWED_HOSTS rejected in production
    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY=strong_secret,
            ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver", "host.docker.internal"],
            ALLOWED_ORIGINS=prod_origin,
            METRICS_AUTH_TOKEN=prod_metrics_token,
        )

    # testserver host rejected in production even alongside a prod hostname
    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY=strong_secret,
            ALLOWED_HOSTS=["api.synthforge.io", "testserver"],
            ALLOWED_ORIGINS=prod_origin,
            METRICS_AUTH_TOKEN=prod_metrics_token,
        )

    # Missing METRICS_AUTH_TOKEN rejected in production
    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY=strong_secret,
            ALLOWED_HOSTS=["api.synthforge.io"],
            ALLOWED_ORIGINS=prod_origin,
            METRICS_AUTH_TOKEN="",
        )

    # Wildcard ALLOWED_ORIGINS rejected (credentials=True)
    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="development",
            ALLOWED_ORIGINS=["*"],
        )

    # Localhost-only ALLOWED_ORIGINS rejected in production
    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY=strong_secret,
            ALLOWED_HOSTS=["api.synthforge.io"],
            ALLOWED_ORIGINS=["http://localhost:3000"],
            METRICS_AUTH_TOKEN=prod_metrics_token,
        )

    # Valid explicit production config succeeds
    prod = Settings(
        APP_ENV="production",
        JWT_SECRET_KEY=strong_secret,
        DATABASE_URL="postgresql+psycopg://synthforge_prod:StrongPgPass123!@postgres:5432/synthforge_db",
        REDIS_URL="redis://:StrongRedisPass123!@redis:6379/0",
        CELERY_BROKER_URL="redis://:StrongRedisPass123!@redis:6379/0",
        CELERY_RESULT_BACKEND="redis://:StrongRedisPass123!@redis:6379/1",
        MLFLOW_TRACKING_URI="http://mlflow:5000",
        MLFLOW_BACKEND_STORE_URI="postgresql+psycopg2://mlflow:StrongMlflowPg123!@postgres:5432/mlflow_db",
        MLFLOW_TRACKING_USERNAME="synthforge_mlflow_svc",
        MLFLOW_TRACKING_PASSWORD="StrongMlflowPass123!",
        ALLOWED_HOSTS=["api.synthforge.io"],
        ALLOWED_ORIGINS=["https://app.synthforge.io/"],
        TRUSTED_PROXY_CIDRS=["172.16.0.0/12"],
        METRICS_AUTH_TOKEN=prod_metrics_token,
    )
    assert prod.normalized_allowed_origins == ["https://app.synthforge.io"]


def test_auth008_cors_preflight_and_csrf_origin_alignment():
    with TestClient(app) as client:
        # Allowed origin preflight succeeds
        r_preflight_ok = client.options(
            "/api/v1/auth/login",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type, X-Requested-With",
            },
        )
        assert r_preflight_ok.status_code == 200
        assert (
            r_preflight_ok.headers.get("access-control-allow-origin")
            == "http://localhost:3000"
        )

        # Unknown origin preflight does not receive ACAO
        r_preflight_bad = client.options(
            "/api/v1/auth/login",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert r_preflight_bad.headers.get("access-control-allow-origin") is None
