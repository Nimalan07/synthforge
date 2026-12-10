import uuid
from datetime import timedelta

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core.auth import (
    ADMIN_ROLES,
    READ_ROLES,
    WRITE_ROLES,
    get_current_membership,
    require_roles,
)
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.main import app
from app.models import Organization, OrganizationMember, User


@pytest.fixture()
def client():
    return TestClient(app)


def test_register_login_me_and_token_validation(client):
    suffix = uuid.uuid4().hex[:8]
    email = f"auth_{suffix}@synthforge.dev"
    password = "StrongPassword!123"

    r_reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "display_name": "Auth Tester",
            "password": password,
        },
    )
    assert r_reg.status_code == 201, r_reg.text
    reg_data = r_reg.json()
    assert reg_data["email"] == email
    assert "password_hash" not in reg_data
    user_id = uuid.UUID(reg_data["id"])

    try:
        # Duplicate email rejected
        r_dup = client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "display_name": "Duplicate",
                "password": password,
            },
        )
        assert r_dup.status_code == 409

        # Wrong password rejected
        r_bad_pw = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "WrongPassword"},
        )
        assert r_bad_pw.status_code == 401

        # Valid login
        r_login = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        assert r_login.status_code == 200
        token = r_login.json()["access_token"]
        assert "password_hash" not in r_login.json()["user"]

        # Valid /auth/me
        r_me = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r_me.status_code == 200
        assert r_me.json()["email"] == email

        # Missing token (fresh client without cookies or Bearer header)
        assert TestClient(app).get("/api/v1/auth/me").status_code == 401

        # Invalid token
        assert (
            client.get(
                "/api/v1/auth/me",
                headers={"Authorization": "Bearer invalid.jwt.token"},
            ).status_code
            == 401
        )

        # Expired token
        expired_token = create_access_token(
            user_id=user_id,
            email=email,
            expires_delta=timedelta(seconds=-10),
        )
        assert (
            client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {expired_token}"},
            ).status_code
            == 401
        )

        # Inactive user rejected
        with SessionLocal() as db:
            u = db.get(User, user_id)
            u.is_active = False
            db.commit()

        assert (
            client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {token}"},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": password},
            ).status_code
            == 401
        )
    finally:
        with SessionLocal() as db:
            u = db.get(User, user_id)
            if u is not None:
                db.delete(u)
                db.commit()


def test_rbac_roles_and_membership_isolation():
    probe_app = FastAPI()

    @probe_app.get("/read")
    def read_ep(m=Depends(require_roles(*READ_ROLES))):
        return {"role": m.role}

    @probe_app.post("/write")
    def write_ep(m=Depends(require_roles(*WRITE_ROLES))):
        return {"role": m.role}

    @probe_app.post("/admin")
    def admin_ep(m=Depends(require_roles(*ADMIN_ROLES))):
        return {"role": m.role}

    @probe_app.get("/member")
    def member_ep(m=Depends(get_current_membership)):
        return {"role": m.role}

    probe_client = TestClient(probe_app)
    suffix = uuid.uuid4().hex[:8]

    with SessionLocal() as db:
        u_owner = User(email=f"own_{suffix}@synthforge.dev", display_name="Owner")
        u_member = User(email=f"mem_{suffix}@synthforge.dev", display_name="Member")
        u_viewer = User(email=f"view_{suffix}@synthforge.dev", display_name="Viewer")
        u_outsider = User(email=f"out_{suffix}@synthforge.dev", display_name="Outsider")
        db.add_all([u_owner, u_member, u_viewer, u_outsider])
        db.flush()

        org = Organization(name=f"RBAC Org {suffix}", created_by_user_id=u_owner.id)
        db.add(org)
        db.flush()

        db.add_all(
            [
                OrganizationMember(organization_id=org.id, user_id=u_owner.id, role="owner"),
                OrganizationMember(organization_id=org.id, user_id=u_member.id, role="member"),
                OrganizationMember(organization_id=org.id, user_id=u_viewer.id, role="viewer"),
            ]
        )
        db.commit()

        org_id = str(org.id)
        t_owner = create_access_token(u_owner.id, u_owner.email)
        t_member = create_access_token(u_member.id, u_member.email)
        t_viewer = create_access_token(u_viewer.id, u_viewer.email)
        t_outsider = create_access_token(u_outsider.id, u_outsider.email)
        user_ids = [u_owner.id, u_member.id, u_viewer.id, u_outsider.id]

    try:
        # Outsider with X-Organization-Id header gets 403
        assert (
            probe_client.get(
                "/member",
                headers={"Authorization": f"Bearer {t_outsider}", "X-Organization-Id": org_id},
            ).status_code
            == 403
        )

        # Viewer: read=200, write=403, admin=403
        v_headers = {"Authorization": f"Bearer {t_viewer}", "X-Organization-Id": org_id}
        assert probe_client.get("/read", headers=v_headers).status_code == 200
        assert probe_client.post("/write", headers=v_headers).status_code == 403
        assert probe_client.post("/admin", headers=v_headers).status_code == 403

        # Member: read=200, write=200, admin=403
        m_headers = {"Authorization": f"Bearer {t_member}", "X-Organization-Id": org_id}
        assert probe_client.get("/read", headers=m_headers).status_code == 200
        assert probe_client.post("/write", headers=m_headers).status_code == 200
        assert probe_client.post("/admin", headers=m_headers).status_code == 403

        # Owner: read=200, write=200, admin=200
        o_headers = {"Authorization": f"Bearer {t_owner}", "X-Organization-Id": org_id}
        assert probe_client.get("/read", headers=o_headers).status_code == 200
        assert probe_client.post("/write", headers=o_headers).status_code == 200
        assert probe_client.post("/admin", headers=o_headers).status_code == 200
    finally:
        with SessionLocal() as db:
            o = db.get(Organization, uuid.UUID(org_id))
            if o is not None:
                db.delete(o)
            for uid in user_ids:
                u = db.get(User, uid)
                if u is not None:
                    db.delete(u)
            db.commit()


def test_httponly_cookie_login_and_logout(client):
    suffix = uuid.uuid4().hex[:8]
    email = f"cookie_{suffix}@synthforge.dev"
    password = "StrongPassword!123"

    r_reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "display_name": "Cookie User", "password": password},
    )
    assert r_reg.status_code == 201
    user_id = uuid.UUID(r_reg.json()["id"])

    try:
        r_login = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        assert r_login.status_code == 200
        set_cookie = r_login.headers.get("set-cookie", "")
        assert "synthforge_access_token=" in set_cookie
        assert "HttpOnly" in set_cookie

        # TestClient automatically stores and sends the HttpOnly cookie
        r_me = client.get("/api/v1/auth/me")
        assert r_me.status_code == 200
        assert r_me.json()["email"] == email

        r_logout = client.post(
            "/api/v1/auth/logout",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert r_logout.status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 401
    finally:
        with SessionLocal() as db:
            u = db.get(User, user_id)
            if u is not None:
                db.delete(u)
                db.commit()
