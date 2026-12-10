from datetime import datetime, timedelta, timezone
import uuid

from fastapi.testclient import TestClient
import jwt
import pytest
import redis

from app.core import rate_limit as rate_limit_module
from app.core import token_revocation as revocation_module
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.redis_client import get_redis_client
from app.core.security import create_access_token, decode_access_token, hash_password
from app.main import app
from app.models import Organization, OrganizationMember, User


def _clear_rate_limit_keys():
    client = get_redis_client()
    for pattern in ("rl:login:*", "rl:register:*"):
        keys = list(client.scan_iter(match=pattern, count=200))
        if keys:
            client.delete(*keys)


# ---------------------------------------------------------------------------
# AUTH-004: Redis-backed rate limiting
# ---------------------------------------------------------------------------


def test_auth004_login_rate_limit_account_normalization_ttl_and_retry_after(monkeypatch):
    _clear_rate_limit_keys()
    suffix = uuid.uuid4().hex[:8]
    email = f"rl_user_{suffix}@synthforge.dev"
    with SessionLocal() as db:
        user = User(
            email=email,
            display_name="RL User",
            password_hash=hash_password("CorrectPass123!"),
            is_active=True,
        )
        db.add(user)
        db.commit()

    monkeypatch.setattr(settings, "AUTH_LOGIN_ACCOUNT_MAX_ATTEMPTS", 3)
    monkeypatch.setattr(settings, "AUTH_LOGIN_ACCOUNT_WINDOW_SECONDS", 60)
    monkeypatch.setattr(settings, "AUTH_LOGIN_IP_MAX_ATTEMPTS", 50)

    with TestClient(app) as client:
        # 3 failed attempts with different casing/whitespace normalize to same account key
        variants = [
            email,
            f"  {email.upper()} ",
            email.capitalize(),
        ]
        for variant in variants:
            r = client.post(
                "/api/v1/auth/login",
                json={"email": variant, "password": "WrongPassword!"},
            )
            assert r.status_code == 401

        # 4th attempt triggers 429 with meaningful Retry-After
        r_limited = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "CorrectPass123!"},
        )
        assert r_limited.status_code == 429
        retry_after = int(r_limited.headers.get("Retry-After", "0"))
        assert 1 <= retry_after <= 60

    # Verify Redis keys do NOT store raw email and have positive TTL
    r_client = get_redis_client()
    acct_hash = rate_limit_module.normalize_email_identifier(email)
    acct_key = f"rl:login:acct:{acct_hash}"
    assert r_client.exists(acct_key) == 1
    assert r_client.ttl(acct_key) > 0
    all_keys = list(r_client.scan_iter(match="rl:login:*", count=200))
    assert all(email not in k for k in all_keys)
    _clear_rate_limit_keys()


def test_auth004_ip_isolation_and_registration_rate_limit(monkeypatch):
    _clear_rate_limit_keys()
    monkeypatch.setattr(settings, "AUTH_REGISTER_IP_MAX_ATTEMPTS", 2)
    monkeypatch.setattr(settings, "AUTH_REGISTER_IP_WINDOW_SECONDS", 60)

    current_ip = {"host": "198.51.100.10"}
    monkeypatch.setattr(
        rate_limit_module,
        "extract_client_ip",
        lambda _req: current_ip["host"],
    )

    suffix = uuid.uuid4().hex[:8]
    with TestClient(app) as client:
        # 2 registrations from IP 1 succeed
        for i in range(2):
            r = client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"ip1_{i}_{suffix}@synthforge.dev",
                    "display_name": f"IP1 {i}",
                    "password": "StrongPassword123!",
                },
            )
            assert r.status_code == 201

        # 3rd registration from IP 1 is rate-limited
        r_blocked = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"ip1_blocked_{suffix}@synthforge.dev",
                "display_name": "Blocked",
                "password": "StrongPassword123!",
            },
        )
        assert r_blocked.status_code == 429
        assert int(r_blocked.headers.get("Retry-After", "0")) >= 1

        # Different client IP has an independent limit
        current_ip["host"] = "198.51.100.11"
        r_other_ip = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"ip2_{suffix}@synthforge.dev",
                "display_name": "IP2",
                "password": "StrongPassword123!",
            },
        )
        assert r_other_ip.status_code == 201

    _clear_rate_limit_keys()


def test_auth004_redis_outage_fails_closed(monkeypatch):
    class BrokenRedis:
        def eval(self, *args, **kwargs):
            raise redis.ConnectionError("Redis unavailable")

    monkeypatch.setattr(rate_limit_module, "get_redis_client", lambda: BrokenRedis())

    with TestClient(app) as client:
        r_login = client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@synthforge.dev", "password": "Password123!"},
        )
        assert r_login.status_code == 503

        r_reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": "nobody@synthforge.dev",
                "display_name": "Nobody",
                "password": "Password123!",
            },
        )
        assert r_reg.status_code == 503


# ---------------------------------------------------------------------------
# AUTH-005: JWT jti revocation and secure logout
# ---------------------------------------------------------------------------


def test_auth005_jwt_jti_uniqueness_and_missing_jti_rejected():
    uid = uuid.uuid4()
    t1 = create_access_token(uid, "u@synthforge.dev")
    t2 = create_access_token(uid, "u@synthforge.dev")
    p1 = decode_access_token(t1)
    p2 = decode_access_token(t2)
    assert p1["jti"]
    assert p2["jti"]
    assert p1["jti"] != p2["jti"]

    # Legacy token without jti is rejected immediately
    now = datetime.now(timezone.utc)
    legacy_token = jwt.encode(
        {
            "sub": str(uid),
            "email": "u@synthforge.dev",
            "iat": now,
            "exp": now + timedelta(minutes=10),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    with TestClient(app) as client:
        r = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {legacy_token}"},
        )
        assert r.status_code == 401


def test_auth005_logout_revokes_cookie_and_bearer_token_and_sets_ttl():
    _clear_rate_limit_keys()
    suffix = uuid.uuid4().hex[:8]
    email = f"logout_{suffix}@synthforge.dev"

    with TestClient(app) as client:
        r_reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "display_name": "Logout User",
                "password": "StrongPassword123!",
            },
        )
        assert r_reg.status_code == 201

        r_login = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "StrongPassword123!"},
        )
        assert r_login.status_code == 200
        token = r_login.json()["access_token"]
        jti = decode_access_token(token)["jti"]

        # Valid before logout (cookie and Bearer)
        assert client.get("/api/v1/auth/me").status_code == 200
        assert (
            client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {token}"},
            ).status_code
            == 200
        )

        # Logout via cookie (+ CSRF header)
        r_logout = client.post(
            "/api/v1/auth/logout",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert r_logout.status_code == 200
        assert r_logout.json() == {"status": "logged_out"}

        # Revocation entry exists in Redis with bounded TTL
        r_client = get_redis_client()
        rev_key = f"jwt:revoked:{jti}"
        assert r_client.exists(rev_key) == 1
        ttl = r_client.ttl(rev_key)
        assert 1 <= ttl <= settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60

        # Cookie auth is rejected (401)
        assert client.get("/api/v1/auth/me").status_code == 401
        # Even re-presenting the raw token as Bearer or cookie is rejected (401)
        assert (
            client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {token}"},
            ).status_code
            == 401
        )
        with TestClient(app) as cookie_client:
            cookie_client.cookies.set("synthforge_access_token", token)
            assert cookie_client.get("/api/v1/auth/me").status_code == 401

        r_client.delete(rev_key)


def test_auth005_logout_revokes_bearer_when_used_without_cookie():
    _clear_rate_limit_keys()
    suffix = uuid.uuid4().hex[:8]
    email = f"bearer_out_{suffix}@synthforge.dev"

    with TestClient(app) as client:
        client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "display_name": "Bearer Logout",
                "password": "StrongPassword123!",
            },
        )
        r_login = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "StrongPassword123!"},
        )
        token = r_login.json()["access_token"]
        jti = decode_access_token(token)["jti"]

    # Fresh client with only Bearer token
    with TestClient(app) as bearer_client:
        assert (
            bearer_client.post(
                "/api/v1/auth/logout",
                headers={"Authorization": f"Bearer {token}"},
            ).status_code
            == 200
        )
        assert (
            bearer_client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {token}"},
            ).status_code
            == 401
        )

    get_redis_client().delete(f"jwt:revoked:{jti}")


def test_auth005_redis_outage_blocks_token_validation(monkeypatch):
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        user = User(
            email=f"outage_{suffix}@synthforge.dev",
            display_name="Outage User",
            is_active=True,
        )
        db.add(user)
        db.commit()
        token = create_access_token(user.id, user.email)

    class BrokenRedis:
        def exists(self, *args, **kwargs):
            raise redis.ConnectionError("Redis unavailable")

    monkeypatch.setattr(revocation_module, "get_redis_client", lambda: BrokenRedis())

    with TestClient(app) as client:
        r = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 503


# ---------------------------------------------------------------------------
# AUTH-006: CSRF protection for cookie-authenticated mutations
# ---------------------------------------------------------------------------


def test_auth006_csrf_protection_cookie_vs_bearer_and_origin_validation():
    _clear_rate_limit_keys()
    suffix = uuid.uuid4().hex[:8]
    email = f"csrf_{suffix}@synthforge.dev"

    with SessionLocal() as db:
        user = User(
            email=email,
            display_name="CSRF User",
            password_hash=hash_password("StrongPassword123!"),
            is_active=True,
        )
        db.add(user)
        db.flush()
        org = Organization(name=f"CSRFOrg {suffix}", created_by_user_id=user.id)
        db.add(org)
        db.flush()
        db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role="owner"))
        db.commit()
        org_id = org.id

    with TestClient(app) as client:
        r_login = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "StrongPassword123!"},
        )
        assert r_login.status_code == 200
        token = r_login.json()["access_token"]

        # Safe GET/HEAD unaffected without X-Requested-With
        assert client.get("/api/v1/auth/me").status_code == 200
        assert client.head("/api/v1/health").status_code in (200, 405)

        # Cookie-authenticated POST without X-Requested-With -> 403
        r_no_hdr = client.post(
            f"/api/v1/organizations/{org_id}/projects",
            json={"name": "Blocked Project"},
        )
        assert r_no_hdr.status_code == 403

        # Cookie-authenticated PUT, PATCH, DELETE without X-Requested-With -> 403
        assert (
            client.patch(
                f"/api/v1/organizations/{org_id}/members/{uuid.uuid4()}",
                json={"role": "admin"},
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"/api/v1/organizations/{org_id}/members/{uuid.uuid4()}",
            ).status_code
            == 403
        )
        assert (
            client.put(
                f"/api/v1/organizations/{org_id}",
                json={"name": "Put Blocked"},
            ).status_code
            == 403
        )

        # Untrusted Origin or null Origin with X-Requested-With -> 403
        r_bad_origin = client.post(
            f"/api/v1/organizations/{org_id}/projects",
            json={"name": "Cross Origin Project"},
            headers={
                "X-Requested-With": "XMLHttpRequest",
                "Origin": "https://evil.example",
            },
        )
        assert r_bad_origin.status_code == 403

        r_null_origin = client.post(
            f"/api/v1/organizations/{org_id}/projects",
            json={"name": "Null Origin Project"},
            headers={
                "X-Requested-With": "XMLHttpRequest",
                "Origin": "null",
            },
        )
        assert r_null_origin.status_code == 403

        # Valid X-Requested-With + allowed Origin -> 201
        r_ok = client.post(
            f"/api/v1/organizations/{org_id}/projects",
            json={"name": "Allowed Project"},
            headers={
                "X-Requested-With": "XMLHttpRequest",
                "Origin": "http://localhost:3000",
            },
        )
        assert r_ok.status_code == 201

        # Bearer-authenticated mutation works without X-Requested-With
        r_bearer = client.post(
            f"/api/v1/organizations/{org_id}/projects",
            json={"name": "Bearer Project"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r_bearer.status_code == 201
