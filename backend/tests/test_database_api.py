import uuid

from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.main import app
from app.models import Organization, Project, User
from tests.auth_helpers import authenticate_test_client

client = TestClient(app)


def test_database_health():
    response = client.get("/api/v1/health/database")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "database": "connected"}


def test_user_organization_project_workflow_and_constraints():
    suffix = uuid.uuid4().hex[:8]
    email = f"test_{suffix}@synthforge.dev"
    user_id = None
    org_id = None
    org2_id = None

    try:
        # 1. Unauthenticated org creation -> 401
        unauth_client = TestClient(app)
        assert (
            unauth_client.post(
                "/api/v1/organizations/",
                json={"name": f"Bad Org {suffix}"},
            ).status_code
            == 401
        )

        # 2. Register & authenticate valid user -> 201 + 200
        user_id = authenticate_test_client(client, email, "Test Admin")

        # 3. Duplicate email on registration -> 409
        r_dup_user = client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "display_name": "Duplicate",
                "password": "TestPassword123!",
            },
        )
        assert r_dup_user.status_code == 409
        assert r_dup_user.json()["detail"] == "Email already registered"

        # 4. Create organization with valid owner -> 201
        r_org = client.post(
            "/api/v1/organizations/",
            json={
                "name": f"Org One {suffix}",
                "description": "Primary test org",
                "owner_user_id": str(user_id),
            },
        )
        assert r_org.status_code == 201
        org_id = uuid.UUID(r_org.json()["id"])

        # 5. Create project -> 201
        project_name = f"Customer Privacy {suffix}"
        r_proj = client.post(
            f"/api/v1/organizations/{org_id}/projects/",
            json={"name": project_name, "description": "Test project"},
        )
        assert r_proj.status_code == 201
        assert r_proj.json()["name"] == project_name

        # 6. Duplicate project name in same organization -> 409
        r_dup_proj = client.post(
            f"/api/v1/organizations/{org_id}/projects/",
            json={"name": project_name, "description": "Dup"},
        )
        assert r_dup_proj.status_code == 409
        assert (
            r_dup_proj.json()["detail"]
            == "Project name already exists in this organization"
        )

        # 7. Same project name in another organization -> 201
        r_org2 = client.post(
            "/api/v1/organizations/",
            json={
                "name": f"Org Two {suffix}",
                "owner_user_id": str(user_id),
            },
        )
        assert r_org2.status_code == 201
        org2_id = uuid.UUID(r_org2.json()["id"])

        r_proj2 = client.post(
            f"/api/v1/organizations/{org2_id}/projects/",
            json={"name": project_name},
        )
        assert r_proj2.status_code == 201

        # 8. Unknown organization -> 404
        r_unknown_org = client.post(
            f"/api/v1/organizations/{uuid.uuid4()}/projects/",
            json={"name": "Ghost Project"},
        )
        assert r_unknown_org.status_code == 404

        # 9. List projects in organization
        r_list = client.get(f"/api/v1/organizations/{org_id}/projects/")
        assert r_list.status_code == 200
        assert any(p["name"] == project_name for p in r_list.json())
    finally:
        with SessionLocal() as db:
            for oid in (org_id, org2_id):
                if oid is not None:
                    org = db.get(Organization, oid)
                    if org is not None:
                        db.delete(org)
            if user_id is not None:
                user = db.get(User, user_id)
                if user is not None:
                    db.delete(user)
            db.commit()
