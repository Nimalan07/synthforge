import uuid

from fastapi.testclient import TestClient


def authenticate_test_client(
    client: TestClient,
    email: str,
    display_name: str = "Test User",
) -> uuid.UUID:
    """Register and log in a test user, attaching a real JWT Bearer token to client."""
    r_reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "display_name": display_name,
            "password": "TestPassword!123",
        },
    )
    assert r_reg.status_code == 201, r_reg.text
    user_id = uuid.UUID(r_reg.json()["id"])

    r_login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "TestPassword!123"},
    )
    assert r_login.status_code == 200, r_login.text
    token = r_login.json()["access_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return user_id
