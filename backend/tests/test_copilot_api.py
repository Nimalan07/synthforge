import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.main import app
from app.models import (
    Dataset,
    DatasetVersion,
    Organization,
    OrganizationMember,
    Project,
    SynthesisRun,
    User,
    UtilityEvaluationRun,
)
from app.services.copilot import graph as copilot_graph_module


@pytest.fixture()
def api_client():
    return TestClient(app)


@pytest.fixture()
def org_run_fixture():
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        u1 = User(email=f"cap1_{suffix}@synthforge.dev", display_name="Cap1")
        u2 = User(email=f"cap2_{suffix}@synthforge.dev", display_name="Cap2")
        db.add_all([u1, u2])
        db.flush()

        org1 = Organization(name=f"CapOrg1 {suffix}", created_by_user_id=u1.id)
        org2 = Organization(name=f"CapOrg2 {suffix}", created_by_user_id=u2.id)
        db.add_all([org1, org2])
        db.flush()
        db.add_all(
            [
                OrganizationMember(organization_id=org1.id, user_id=u1.id, role="owner"),
                OrganizationMember(organization_id=org2.id, user_id=u2.id, role="owner"),
            ]
        )

        p1 = Project(organization_id=org1.id, name=f"CapProj1 {suffix}")
        p2 = Project(organization_id=org2.id, name=f"CapProj2 {suffix}")
        db.add_all([p1, p2])
        db.flush()

        ds1 = Dataset(
            project_id=p1.id,
            name="CapDS1",
            original_filename="d1.csv",
            storage_key=f"datasets/cap1_{suffix}.csv",
            file_format="csv",
            file_size_bytes=256,
            row_count=50,
            column_count=3,
        )
        ds2 = Dataset(
            project_id=p2.id,
            name="CapDS2",
            original_filename="d2.csv",
            storage_key=f"datasets/cap2_{suffix}.csv",
            file_format="csv",
            file_size_bytes=256,
            row_count=50,
            column_count=3,
        )
        db.add_all([ds1, ds2])
        db.flush()

        v1 = DatasetVersion(
            dataset_id=ds1.id,
            version_number=3,
            original_filename="d1.csv",
            storage_key=f"datasets/cap1_v3_{suffix}.csv",
            file_format="csv",
            file_size_bytes=256,
            sha256_hash="c" * 64,
            row_count=50,
            column_count=3,
        )
        v2 = DatasetVersion(
            dataset_id=ds2.id,
            version_number=1,
            original_filename="d2.csv",
            storage_key=f"datasets/cap2_v1_{suffix}.csv",
            file_format="csv",
            file_size_bytes=256,
            sha256_hash="d" * 64,
            row_count=50,
            column_count=3,
        )
        db.add_all([v1, v2])
        db.flush()

        syn1 = SynthesisRun(
            dataset_version_id=v1.id,
            algorithm="ctgan",
            status="succeeded",
            configuration={"algorithm": "ctgan", "num_rows": 50},
            requested_rows=50,
            generated_rows=50,
        )
        syn2 = SynthesisRun(
            dataset_version_id=v2.id,
            algorithm="tvae",
            status="succeeded",
            configuration={"algorithm": "tvae", "num_rows": 50},
            requested_rows=50,
            generated_rows=50,
        )
        db.add_all([syn1, syn2])
        db.flush()

        ut1 = UtilityEvaluationRun(
            synthesis_run_id=syn1.id,
            target_column="approved",
            task_type="classification",
            model_family="random_forest",
            status="succeeded",
            utility_score=0.61,
            tstr_to_trtr_ratio=0.72,
            results={
                "primary_metric": "f1",
                "trtr": {"f1": 0.85},
                "tstr": {"f1": 0.61},
            },
        )
        db.add(ut1)
        db.commit()

        ids = {
            "org1_id": str(org1.id),
            "org2_id": str(org2.id),
            "u1_id": str(u1.id),
            "u2_id": str(u2.id),
            "u1_token": create_access_token(u1.id, u1.email),
            "syn1_id": str(syn1.id),
            "syn2_id": str(syn2.id),
        }

    yield ids

    with SessionLocal() as db:
        for oid in (uuid.UUID(ids["org1_id"]), uuid.UUID(ids["org2_id"])):
            obj = db.get(Organization, oid)
            if obj is not None:
                db.delete(obj)
        for uid in (uuid.UUID(ids["u1_id"]), uuid.UUID(ids["u2_id"])):
            obj = db.get(User, uid)
            if obj is not None:
                db.delete(obj)
        db.commit()


def test_copilot_health_and_capabilities(api_client):
    r_health = api_client.get("/api/v1/copilot/health")
    assert r_health.status_code == 200
    data = r_health.json()
    assert data["graph_ready"] is True
    assert data["model"]

    r_caps = api_client.get("/api/v1/copilot/capabilities")
    assert r_caps.status_code == 200
    agents = {c["agent"] for c in r_caps.json()}
    assert agents == {"fidelity", "privacy", "utility", "recommendation"}


def test_copilot_chat_provenance_and_auth_checks(api_client, org_run_fixture, monkeypatch):
    class FakeLLM:
        def invoke(self, messages):
            return SimpleNamespace(content="TSTR F1 is 0.61 compared to TRTR F1 0.85.")

    monkeypatch.setattr(copilot_graph_module, "llm", FakeLLM())
    headers = {"Authorization": f"Bearer {org_run_fixture['u1_token']}"}

    # 1. Valid grounded utility chat
    r_ok = api_client.post(
        "/api/v1/copilot/chat",
        headers=headers,
        json={
            "question": "Why is my utility score low?",
            "organization_id": org_run_fixture["org1_id"],
            "synthesis_run_id": org_run_fixture["syn1_id"],
        },
    )
    assert r_ok.status_code == 200, r_ok.text
    body = r_ok.json()
    assert body["agent"] == "utility"
    assert body["context_used"] is True
    assert body["sources"]["synthesis_run_id"] == org_run_fixture["syn1_id"]
    assert body["sources"]["dataset_version"] == 3

    # 2. Unauthenticated chat rejected
    r_unauth = api_client.post(
        "/api/v1/copilot/chat",
        json={
            "question": "Explain this run",
            "synthesis_run_id": org_run_fixture["syn1_id"],
        },
    )
    assert r_unauth.status_code == 401

    # 3. Cross-organization isolation
    r_cross = api_client.post(
        "/api/v1/copilot/chat",
        headers=headers,
        json={
            "question": "Explain org2 run",
            "organization_id": org_run_fixture["org1_id"],
            "synthesis_run_id": org_run_fixture["syn2_id"],
        },
    )
    assert r_cross.status_code == 403

    # 4. Question size limit (>2000 chars)
    r_long = api_client.post(
        "/api/v1/copilot/chat",
        headers=headers,
        json={"question": "x" * 2001},
    )
    assert r_long.status_code == 422


def test_copilot_error_handling_unavailable_timeout_malformed(
    api_client, org_run_fixture, monkeypatch
):
    headers = {"Authorization": f"Bearer {org_run_fixture['u1_token']}"}

    class UnavailableLLM:
        def invoke(self, messages):
            raise ConnectionError("Ollama connection refused")

    monkeypatch.setattr(copilot_graph_module, "llm", UnavailableLLM())
    r_unavail = api_client.post(
        "/api/v1/copilot/chat",
        headers=headers,
        json={"question": "What is TSTR?"},
    )
    assert r_unavail.status_code == 503

    class TimeoutLLM:
        def invoke(self, messages):
            raise TimeoutError("Read timed out")

    monkeypatch.setattr(copilot_graph_module, "llm", TimeoutLLM())
    r_timeout = api_client.post(
        "/api/v1/copilot/chat",
        headers=headers,
        json={"question": "What is TSTR?"},
    )
    assert r_timeout.status_code == 504

    class EmptyLLM:
        def invoke(self, messages):
            return SimpleNamespace(content="  ")

    monkeypatch.setattr(copilot_graph_module, "llm", EmptyLLM())
    r_bad = api_client.post(
        "/api/v1/copilot/chat",
        headers=headers,
        json={"question": "What should I do next?"},
    )
    assert r_bad.status_code == 502
