import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.main import app
from app.models import (
    BackgroundJob,
    Dataset,
    DatasetVersion,
    EvaluationRun,
    Organization,
    OrganizationMember,
    Project,
    SynthesisRun,
    User,
)
from app.services.copilot import graph as copilot_graph_module


@pytest.fixture()
def multi_tenant_env(tmp_path):
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        u_a_owner = User(email=f"a_own_{suffix}@synthforge.dev", display_name="OrgA Owner")
        u_a_viewer = User(email=f"a_view_{suffix}@synthforge.dev", display_name="OrgA Viewer")
        u_a_member = User(email=f"a_mem_{suffix}@synthforge.dev", display_name="OrgA Member")
        u_a_admin = User(email=f"a_adm_{suffix}@synthforge.dev", display_name="OrgA Admin")
        u_b_owner = User(email=f"b_own_{suffix}@synthforge.dev", display_name="OrgB Owner")
        u_outsider = User(email=f"out_{suffix}@synthforge.dev", display_name="Outsider")
        db.add_all([u_a_owner, u_a_viewer, u_a_member, u_a_admin, u_b_owner, u_outsider])
        db.flush()

        org_a = Organization(name=f"TenantA {suffix}", created_by_user_id=u_a_owner.id)
        org_b = Organization(name=f"TenantB {suffix}", created_by_user_id=u_b_owner.id)
        db.add_all([org_a, org_b])
        db.flush()

        db.add_all(
            [
                OrganizationMember(organization_id=org_a.id, user_id=u_a_owner.id, role="owner"),
                OrganizationMember(organization_id=org_a.id, user_id=u_a_viewer.id, role="viewer"),
                OrganizationMember(organization_id=org_a.id, user_id=u_a_member.id, role="member"),
                OrganizationMember(organization_id=org_a.id, user_id=u_a_admin.id, role="admin"),
                OrganizationMember(organization_id=org_b.id, user_id=u_b_owner.id, role="owner"),
            ]
        )
        db.flush()

        proj_a = Project(organization_id=org_a.id, name=f"ProjA {suffix}")
        proj_b = Project(organization_id=org_b.id, name=f"ProjB {suffix}")
        db.add_all([proj_a, proj_b])
        db.flush()

        ds_b = Dataset(
            project_id=proj_b.id,
            name="OrgB Secret",
            original_filename="b.csv",
            storage_key=f"datasets/b_{suffix}.csv",
            file_format="csv",
            file_size_bytes=128,
            row_count=10,
            column_count=2,
        )
        ds_a = Dataset(
            project_id=proj_a.id,
            name="OrgA Data",
            original_filename="a.csv",
            storage_key=f"datasets/a_{suffix}.csv",
            file_format="csv",
            file_size_bytes=128,
            row_count=10,
            column_count=2,
        )
        db.add_all([ds_a, ds_b])
        db.flush()

        ver_a = DatasetVersion(
            dataset_id=ds_a.id,
            version_number=1,
            original_filename="a.csv",
            storage_key=f"datasets/a_v1_{suffix}.csv",
            file_format="csv",
            file_size_bytes=128,
            sha256_hash="e" * 64,
            row_count=10,
            column_count=2,
        )
        ver_b = DatasetVersion(
            dataset_id=ds_b.id,
            version_number=1,
            original_filename="b.csv",
            storage_key=f"datasets/b_v1_{suffix}.csv",
            file_format="csv",
            file_size_bytes=128,
            sha256_hash="f" * 64,
            row_count=10,
            column_count=2,
        )
        db.add_all([ver_a, ver_b])
        db.flush()

        syn_b = SynthesisRun(
            dataset_version_id=ver_b.id,
            algorithm="gaussian_copula",
            status="succeeded",
            configuration={"algorithm": "gaussian_copula", "num_rows": 10},
            requested_rows=10,
            generated_rows=10,
        )
        db.add(syn_b)
        db.flush()

        eval_b = EvaluationRun(
            synthesis_run_id=syn_b.id,
            status="succeeded",
            overall_score=0.88,
        )
        job_b = BackgroundJob(
            job_type="synthesis",
            status="completed",
            organization_id=org_b.id,
            dataset_id=ds_b.id,
            dataset_version_id=ver_b.id,
            synthesis_run_id=syn_b.id,
        )
        db.add_all([eval_b, job_b])
        db.commit()

        data = {
            "org_a_id": str(org_a.id),
            "org_b_id": str(org_b.id),
            "proj_a_id": str(proj_a.id),
            "proj_b_id": str(proj_b.id),
            "ds_a_id": str(ds_a.id),
            "ds_b_id": str(ds_b.id),
            "syn_b_id": str(syn_b.id),
            "eval_b_id": str(eval_b.id),
            "job_b_id": str(job_b.id),
            "u_a_owner_id": str(u_a_owner.id),
            "u_a_admin_id": str(u_a_admin.id),
            "u_outsider_id": str(u_outsider.id),
            "t_a_owner": create_access_token(u_a_owner.id, u_a_owner.email),
            "t_a_viewer": create_access_token(u_a_viewer.id, u_a_viewer.email),
            "t_a_member": create_access_token(u_a_member.id, u_a_member.email),
            "t_a_admin": create_access_token(u_a_admin.id, u_a_admin.email),
            "t_outsider": create_access_token(u_outsider.id, u_outsider.email),
            "user_ids": [
                u_a_owner.id,
                u_a_viewer.id,
                u_a_member.id,
                u_a_admin.id,
                u_b_owner.id,
                u_outsider.id,
            ],
        }

    yield TestClient(app), data

    with SessionLocal() as db:
        for oid in (uuid.UUID(data["org_a_id"]), uuid.UUID(data["org_b_id"])):
            o = db.get(Organization, oid)
            if o is not None:
                db.delete(o)
        for uid in data["user_ids"]:
            u = db.get(User, uid)
            if u is not None:
                db.delete(u)
        db.commit()


def test_unauthenticated_and_invalid_jwt_rejected(multi_tenant_env):
    client, d = multi_tenant_env
    assert client.get("/api/v1/organizations/").status_code == 401
    assert client.get(f"/api/v1/organizations/{d['org_a_id']}/projects/").status_code == 401
    assert client.get(f"/api/v1/datasets/{d['ds_b_id']}").status_code == 401
    assert client.get(f"/api/v1/jobs/{d['job_b_id']}").status_code == 401

    bad_headers = {"Authorization": "Bearer tampered.token.value"}
    assert client.get("/api/v1/organizations/", headers=bad_headers).status_code == 401


def test_cross_tenant_isolation_across_all_resources(multi_tenant_env, monkeypatch):
    client, d = multi_tenant_env
    a_headers = {"Authorization": f"Bearer {d['t_a_owner']}"}
    out_headers = {"Authorization": f"Bearer {d['t_outsider']}"}

    # Outsider with no membership gets 403
    assert (
        client.get(
            f"/api/v1/organizations/{d['org_a_id']}/projects/",
            headers=out_headers,
        ).status_code
        == 403
    )

    # Org A user cannot list Org B projects
    assert (
        client.get(
            f"/api/v1/organizations/{d['org_b_id']}/projects/",
            headers=a_headers,
        ).status_code
        == 403
    )

    # Org A user cannot access or download Org B datasets
    assert client.get(f"/api/v1/datasets/{d['ds_b_id']}", headers=a_headers).status_code == 403
    assert (
        client.get(
            f"/api/v1/datasets/{d['ds_b_id']}/versions/1/download",
            headers=a_headers,
        ).status_code
        == 403
    )

    # Org A user cannot access Org B synthesis runs or evaluations
    assert client.get(f"/api/v1/synthesis-runs/{d['syn_b_id']}", headers=a_headers).status_code == 403
    assert client.get(f"/api/v1/evaluation-runs/{d['eval_b_id']}", headers=a_headers).status_code == 403

    # Global list filters out Org B runs
    syn_list = client.get("/api/v1/synthesis-runs", headers=a_headers).json()
    assert all(r["id"] != d["syn_b_id"] for r in syn_list)

    # Org A user cannot inspect Org B background jobs
    assert client.get(f"/api/v1/jobs/{d['job_b_id']}", headers=a_headers).status_code == 403

    # Org A user cannot retrieve Org B Copilot context (even if body claims org_a_id)
    monkeypatch.setattr(
        copilot_graph_module,
        "llm",
        SimpleNamespace(invoke=lambda msgs: SimpleNamespace(content="nope")),
    )
    r_cop = client.post(
        "/api/v1/copilot/chat",
        headers=a_headers,
        json={
            "question": "Explain Org B run",
            "organization_id": d["org_a_id"],
            "synthesis_run_id": d["syn_b_id"],
        },
    )
    assert r_cop.status_code == 403


def test_rbac_viewer_member_admin_and_owner_safeguards(multi_tenant_env):
    client, d = multi_tenant_env
    viewer_h = {"Authorization": f"Bearer {d['t_a_viewer']}"}
    member_h = {"Authorization": f"Bearer {d['t_a_member']}"}
    admin_h = {"Authorization": f"Bearer {d['t_a_admin']}"}
    owner_h = {"Authorization": f"Bearer {d['t_a_owner']}"}

    # Viewer can read but cannot write
    assert client.get(f"/api/v1/datasets/{d['ds_a_id']}", headers=viewer_h).status_code == 200
    assert (
        client.post(
            f"/api/v1/datasets/{d['ds_a_id']}/versions/1/synthesize",
            headers=viewer_h,
            json={"algorithm": "gaussian_copula", "num_rows": 10},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/projects/{d['proj_a_id']}/datasets",
            headers=viewer_h,
            files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")},
        ).status_code
        == 403
    )

    # Member cannot manage organization membership
    assert (
        client.post(
            f"/api/v1/organizations/{d['org_a_id']}/members",
            headers=member_h,
            json={"user_id": d["u_outsider_id"], "role": "viewer"},
        ).status_code
        == 403
    )

    # Admin can add a viewer, but CANNOT promote themselves or others to owner
    assert (
        client.post(
            f"/api/v1/organizations/{d['org_a_id']}/members",
            headers=admin_h,
            json={"user_id": d["u_outsider_id"], "role": "viewer"},
        ).status_code
        == 201
    )
    assert (
        client.patch(
            f"/api/v1/organizations/{d['org_a_id']}/members/{d['u_a_admin_id']}",
            headers=admin_h,
            json={"role": "owner"},
        ).status_code
        == 403
    )

    # Last owner cannot be demoted or removed
    assert (
        client.patch(
            f"/api/v1/organizations/{d['org_a_id']}/members/{d['u_a_owner_id']}",
            headers=owner_h,
            json={"role": "admin"},
        ).status_code
        == 400
    )
    assert (
        client.delete(
            f"/api/v1/organizations/{d['org_a_id']}/members/{d['u_a_owner_id']}",
            headers=owner_h,
        ).status_code
        == 400
    )
