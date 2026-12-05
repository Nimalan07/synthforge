import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.database import SessionLocal
from app.models import (
    DPSynthesisRun,
    Dataset,
    DatasetVersion,
    EvaluationRun,
    Organization,
    PrivacyEvaluationRun,
    Project,
    SynthesisRun,
    User,
    UtilityEvaluationRun,
)
from app.services.copilot import (
    ask_copilot,
    build_llm_context_prompt,
    get_experiment_context,
)
from app.services.copilot import graph as copilot_graph_module


@pytest.fixture()
def two_orgs_fixture():
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        u1 = User(email=f"u1_{suffix}@synthforge.dev", display_name="Org1 User")
        u2 = User(email=f"u2_{suffix}@synthforge.dev", display_name="Org2 User")
        db.add_all([u1, u2])
        db.flush()

        org1 = Organization(name=f"Org1 {suffix}", created_by_user_id=u1.id)
        org2 = Organization(name=f"Org2 {suffix}", created_by_user_id=u2.id)
        db.add_all([org1, org2])
        db.flush()

        p1 = Project(organization_id=org1.id, name=f"Proj1 {suffix}")
        p2 = Project(organization_id=org2.id, name=f"Proj2 {suffix}")
        db.add_all([p1, p2])
        db.flush()

        ds1 = Dataset(
            project_id=p1.id,
            name="Org1 Customers",
            original_filename="c1.csv",
            storage_key=f"datasets/org1_{suffix}.csv",
            file_format="csv",
            file_size_bytes=512,
            row_count=100,
            column_count=4,
        )
        ds2 = Dataset(
            project_id=p2.id,
            name="Org2 Patients",
            original_filename="p2.csv",
            storage_key=f"datasets/org2_{suffix}.csv",
            file_format="csv",
            file_size_bytes=512,
            row_count=100,
            column_count=4,
        )
        db.add_all([ds1, ds2])
        db.flush()

        v1 = DatasetVersion(
            dataset_id=ds1.id,
            version_number=1,
            original_filename="c1.csv",
            storage_key=f"datasets/org1_v1_{suffix}.csv",
            file_format="csv",
            file_size_bytes=512,
            sha256_hash="a" * 64,
            row_count=100,
            column_count=4,
        )
        v2 = DatasetVersion(
            dataset_id=ds2.id,
            version_number=1,
            original_filename="p2.csv",
            storage_key=f"datasets/org2_v1_{suffix}.csv",
            file_format="csv",
            file_size_bytes=512,
            sha256_hash="b" * 64,
            row_count=100,
            column_count=4,
        )
        db.add_all([v1, v2])
        db.flush()

        syn1 = SynthesisRun(
            dataset_version_id=v1.id,
            algorithm="ctgan",
            status="succeeded",
            configuration={"algorithm": "ctgan", "num_rows": 100, "parameters": {"epochs": 10}},
            requested_rows=100,
            generated_rows=100,
        )
        syn1_no_eval = SynthesisRun(
            dataset_version_id=v1.id,
            algorithm="tvae",
            status="succeeded",
            configuration={"algorithm": "tvae", "num_rows": 50},
            requested_rows=50,
            generated_rows=50,
        )
        syn2 = SynthesisRun(
            dataset_version_id=v2.id,
            algorithm="gaussian_copula",
            status="succeeded",
            configuration={"algorithm": "gaussian_copula", "num_rows": 80},
            requested_rows=80,
            generated_rows=80,
        )
        db.add_all([syn1, syn1_no_eval, syn2])
        db.flush()

        ev1 = EvaluationRun(
            synthesis_run_id=syn1.id,
            status="succeeded",
            overall_score=0.824,
            results={"metrics": {"numerical_similarity": 0.85, "categorical_similarity": 0.80}},
        )
        ut1 = UtilityEvaluationRun(
            synthesis_run_id=syn1.id,
            target_column="approved",
            task_type="classification",
            model_family="random_forest",
            status="succeeded",
            utility_score=0.612,
            tstr_to_trtr_ratio=0.78,
            results={"primary_metric": "f1"},
        )
        pr1 = PrivacyEvaluationRun(
            synthesis_run_id=syn1.id,
            status="succeeded",
            configuration={"sensitive_columns": ["income"]},
            risk_indicators={"overall": "low"},
            results={
                "membership_inference": {"roc_auc": 0.54},
                "nearest_neighbor": {"close_match_rate": 0.08, "exact_match_rate": 0.0},
            },
        )
        dp1 = DPSynthesisRun(
            dataset_version_id=v1.id,
            algorithm="dp_vae",
            status="succeeded",
            dp_status="experimental",
            configuration={"epochs": 5},
            requested_epsilon=2.0,
            achieved_epsilon=1.94,
            delta=1e-5,
            noise_multiplier=1.1,
            max_grad_norm=1.0,
            training_steps=20,
            requested_rows=100,
            generated_rows=100,
            accountant_metadata={"accountant_type": "rdp", "secure_rng": False},
            assumptions=["Numerical bounds clipped"],
        )
        db.add_all([ev1, ut1, pr1, dp1])
        db.commit()

        ids = {
            "org1_id": org1.id,
            "org2_id": org2.id,
            "u1_id": u1.id,
            "u2_id": u2.id,
            "ds1_id": ds1.id,
            "syn1_id": syn1.id,
            "syn1_no_eval_id": syn1_no_eval.id,
            "syn2_id": syn2.id,
            "dp1_id": dp1.id,
        }

    yield ids

    with SessionLocal() as db:
        for oid in (ids["org1_id"], ids["org2_id"]):
            obj = db.get(Organization, oid)
            if obj is not None:
                db.delete(obj)
        for uid in (ids["u1_id"], ids["u2_id"]):
            obj = db.get(User, uid)
            if obj is not None:
                db.delete(obj)
        db.commit()


def test_retrieve_full_experiment_context_and_prompt(two_orgs_fixture):
    with SessionLocal() as db:
        ctx = get_experiment_context(
            db=db,
            organization_id=two_orgs_fixture["org1_id"],
            synthesis_run_id=two_orgs_fixture["syn1_id"],
        )

    assert ctx.experiment.algorithm == "ctgan"
    assert ctx.experiment.dataset_version == 1
    assert ctx.fidelity is not None
    assert ctx.fidelity.overall_score == pytest.approx(0.824)
    assert ctx.utility is not None
    assert ctx.utility.utility_score == pytest.approx(0.612)
    assert ctx.privacy is not None
    assert ctx.privacy.mia_roc_auc == pytest.approx(0.54)
    assert ctx.differential_privacy.verified is False
    assert ctx.differential_privacy.achieved_epsilon is None

    prompt = build_llm_context_prompt(ctx)
    assert str(two_orgs_fixture["syn1_id"]) in prompt
    assert "0.824" in prompt
    assert "storage_key" not in prompt


def test_retrieve_missing_evaluations_does_not_invent_zero(two_orgs_fixture):
    with SessionLocal() as db:
        ctx = get_experiment_context(
            db=db,
            organization_id=two_orgs_fixture["org1_id"],
            synthesis_run_id=two_orgs_fixture["syn1_no_eval_id"],
        )

    assert ctx.fidelity is None
    assert ctx.utility is None
    assert ctx.privacy is None
    assert len(ctx.warnings) == 3


def test_retrieve_dp_run_context(two_orgs_fixture):
    with SessionLocal() as db:
        ctx = get_experiment_context(
            db=db,
            organization_id=two_orgs_fixture["org1_id"],
            dp_run_id=two_orgs_fixture["dp1_id"],
        )

    assert ctx.experiment.algorithm == "dp_vae"
    assert ctx.differential_privacy.verified is False
    assert ctx.differential_privacy.dp_status == "experimental"
    assert ctx.differential_privacy.requested_epsilon == pytest.approx(2.0)
    assert ctx.differential_privacy.achieved_epsilon == pytest.approx(1.94)


def test_invalid_run_id_and_cross_org_isolation(two_orgs_fixture):
    with SessionLocal() as db:
        with pytest.raises(HTTPException) as not_found_exc:
            get_experiment_context(
                db=db,
                organization_id=two_orgs_fixture["org1_id"],
                synthesis_run_id=uuid.uuid4(),
            )
        assert not_found_exc.value.status_code == 404

        with pytest.raises(HTTPException) as forbidden_exc:
            get_experiment_context(
                db=db,
                organization_id=two_orgs_fixture["org1_id"],
                synthesis_run_id=two_orgs_fixture["syn2_id"],
            )
        assert forbidden_exc.value.status_code == 403


def test_langgraph_retrieval_node_and_isolation(two_orgs_fixture, monkeypatch):
    captured_messages = []

    class FakeLLM:
        def invoke(self, messages):
            captured_messages.extend(messages)
            return SimpleNamespace(content="Grounded explanation for CTGAN run.")

    monkeypatch.setattr(copilot_graph_module, "llm", FakeLLM())

    answer = ask_copilot(
        question="Why did fidelity differ from utility?",
        organization_id=str(two_orgs_fixture["org1_id"]),
        synthesis_run_id=str(two_orgs_fixture["syn1_id"]),
    )
    assert "Grounded explanation" in answer
    assert any("0.824" in m.content for m in captured_messages)

    # Cross-org access must fail before calling LLM
    captured_messages.clear()
    with pytest.raises(HTTPException) as exc:
        ask_copilot(
            question="Leak org2 data",
            organization_id=str(two_orgs_fixture["org1_id"]),
            synthesis_run_id=str(two_orgs_fixture["syn2_id"]),
        )
    assert exc.value.status_code == 403
    assert len(captured_messages) == 0
