import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    DPSynthesisRun,
    Dataset,
    DatasetVersion,
    EvaluationRun,
    PrivacyEvaluationRun,
    Project,
    SynthesisRun,
    UtilityEvaluationRun,
)
from app.services.copilot.context_schemas import (
    AttributeInferenceFinding,
    ColumnFidelityFinding,
    DifferentialPrivacyContext,
    ExperimentContext,
    ExperimentMetadata,
    FidelityContext,
    PrivacyContext,
    UtilityContext,
)


def _load_authorized_version(
    db: Session,
    version_id: uuid.UUID,
    organization_id: uuid.UUID,
) -> tuple[DatasetVersion, Dataset, Project]:
    version = db.get(DatasetVersion, version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Dataset version not found")
    dataset = db.get(Dataset, version.dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found")
    project = db.get(Project, dataset.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.organization_id != organization_id:
        raise HTTPException(
            status_code=403,
            detail="Experiment does not belong to the authorized organization",
        )
    return version, dataset, project


def _latest_run(db: Session, model_cls, synthesis_run_id: uuid.UUID):
    succeeded = db.scalar(
        select(model_cls)
        .where(
            model_cls.synthesis_run_id == synthesis_run_id,
            model_cls.status == "succeeded",
        )
        .order_by(model_cls.created_at.desc())
        .limit(1)
    )
    if succeeded is not None:
        return succeeded
    return db.scalar(
        select(model_cls)
        .where(model_cls.synthesis_run_id == synthesis_run_id)
        .order_by(model_cls.created_at.desc())
        .limit(1)
    )


def get_experiment_context(
    db: Session,
    organization_id: uuid.UUID,
    synthesis_run_id: uuid.UUID | None = None,
    dp_run_id: uuid.UUID | None = None,
    dataset_id: uuid.UUID | None = None,
) -> ExperimentContext:
    """Retrieve authorized, PII-free experiment context from PostgreSQL."""
    if dp_run_id is not None:
        dp_run = db.get(DPSynthesisRun, dp_run_id)
        if dp_run is None:
            raise HTTPException(status_code=404, detail="DP synthesis run not found")
        version, dataset, project = _load_authorized_version(
            db, dp_run.dataset_version_id, organization_id
        )
        acct = dp_run.accountant_metadata or {}
        warnings: list[str] = []
        if dp_run.dp_status != "dp_verified":
            warnings.append(
                f"DP run status is '{dp_run.dp_status}', not formally dp_verified."
            )
        return ExperimentContext(
            experiment=ExperimentMetadata(
                dp_run_id=str(dp_run.id),
                organization_id=str(project.organization_id),
                dataset_id=str(dataset.id),
                dataset_name=dataset.name,
                dataset_version_id=str(version.id),
                dataset_version=version.version_number,
                algorithm=dp_run.algorithm,
                status=dp_run.status,
                requested_rows=dp_run.requested_rows,
                generated_rows=dp_run.generated_rows,
                parameters=dp_run.configuration or {},
            ),
            differential_privacy=DifferentialPrivacyContext(
                verified=(dp_run.dp_status == "dp_verified"),
                dp_status=dp_run.dp_status,
                requested_epsilon=dp_run.requested_epsilon,
                achieved_epsilon=dp_run.achieved_epsilon,
                delta=dp_run.delta,
                noise_multiplier=dp_run.noise_multiplier,
                max_grad_norm=dp_run.max_grad_norm,
                training_steps=dp_run.training_steps,
                accountant_type=acct.get("accountant_type"),
                secure_rng=acct.get("secure_rng"),
                assumptions=dp_run.assumptions or [],
            ),
            warnings=warnings,
        )

    if synthesis_run_id is not None:
        syn_run = db.get(SynthesisRun, synthesis_run_id)
        if syn_run is None:
            raise HTTPException(status_code=404, detail="Synthesis run not found")
        version, dataset, project = _load_authorized_version(
            db, syn_run.dataset_version_id, organization_id
        )
    else:
        stmt = (
            select(SynthesisRun)
            .join(DatasetVersion, SynthesisRun.dataset_version_id == DatasetVersion.id)
            .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
            .join(Project, Dataset.project_id == Project.id)
            .where(Project.organization_id == organization_id)
        )
        if dataset_id is not None:
            stmt = stmt.where(Dataset.id == dataset_id)
        syn_run = db.scalar(stmt.order_by(SynthesisRun.created_at.desc()).limit(1))
        if syn_run is None:
            raise HTTPException(
                status_code=404,
                detail="No synthesis run found for the authorized organization",
            )
        version, dataset, project = _load_authorized_version(
            db, syn_run.dataset_version_id, organization_id
        )

    warnings = []

    eval_run = _latest_run(db, EvaluationRun, syn_run.id)
    fidelity_ctx: FidelityContext | None = None
    if eval_run is not None:
        results = eval_run.results or {}
        metrics = results.get("metrics") or {}
        details = results.get("details") or {}

        num_cols = (details.get("numerical") or {}).get("columns") or {}
        weakest_num = [
            ColumnFidelityFinding(
                column=col,
                score=info.get("score"),
                ks_statistic=info.get("ks_statistic"),
                wasserstein_distance=info.get("wasserstein_distance"),
            )
            for col, info in sorted(
                num_cols.items(),
                key=lambda item: item[1].get("score") if item[1].get("score") is not None else 1.0,
            )[:3]
        ]

        cat_cols = (details.get("categorical") or {}).get("columns") or {}
        weakest_cat = [
            ColumnFidelityFinding(
                column=col,
                score=info.get("score"),
                tvd=info.get("tvd"),
                category_coverage=info.get("category_coverage"),
                missing_categories_count=len(info.get("missing_categories") or []),
            )
            for col, info in sorted(
                cat_cols.items(),
                key=lambda item: item[1].get("score") if item[1].get("score") is not None else 1.0,
            )[:3]
        ]

        corr_details = details.get("correlation") or {}
        fidelity_ctx = FidelityContext(
            evaluation_run_id=str(eval_run.id),
            status=eval_run.status,
            overall_score=eval_run.overall_score,
            numerical_similarity=metrics.get("numerical_similarity"),
            categorical_similarity=metrics.get("categorical_similarity"),
            correlation_similarity=metrics.get("correlation_similarity"),
            missingness_similarity=metrics.get("missingness_similarity"),
            correlation_mean_abs_diff=corr_details.get("mean_absolute_difference"),
            weakest_numerical_columns=weakest_num,
            weakest_categorical_columns=weakest_cat,
        )
    else:
        warnings.append("Statistical fidelity evaluation has not been run for this synthesis.")

    util_run = _latest_run(db, UtilityEvaluationRun, syn_run.id)
    utility_ctx: UtilityContext | None = None
    if util_run is not None:
        util_res = util_run.results or {}
        utility_ctx = UtilityContext(
            utility_evaluation_run_id=str(util_run.id),
            status=util_run.status,
            target_column=util_run.target_column,
            task_type=util_run.task_type,
            model_family=util_run.model_family,
            primary_metric=util_res.get("primary_metric"),
            utility_score=util_run.utility_score,
            tstr_to_trtr_ratio=util_run.tstr_to_trtr_ratio,
            trtr_metrics=util_res.get("trtr") or {},
            tstr_metrics=util_res.get("tstr") or {},
            real_train_rows=util_res.get("real_train_rows"),
            real_test_rows=util_res.get("real_test_rows"),
            synthetic_train_rows=util_res.get("synthetic_train_rows"),
        )
    else:
        warnings.append("Downstream ML utility evaluation has not been run for this synthesis.")

    priv_run = _latest_run(db, PrivacyEvaluationRun, syn_run.id)
    privacy_ctx: PrivacyContext | None = None
    if priv_run is not None:
        priv_res = priv_run.results or {}
        mia = priv_res.get("membership_inference") or {}
        nn = priv_res.get("nearest_neighbor") or {}
        attr_block = priv_res.get("attribute_inference") or {}
        attr_map = attr_block.get("attributes") or {}
        attr_findings = [
            AttributeInferenceFinding(
                attribute=attr_name,
                applicable=bool(info.get("applicable", False)),
                task_type=info.get("task_type"),
                metric=info.get("metric"),
                attack_score=info.get("attack_score"),
                baseline_score=info.get("baseline_score"),
                inference_advantage=info.get("inference_advantage"),
                risk_indicator=info.get("risk_indicator"),
            )
            for attr_name, info in attr_map.items()
            if isinstance(info, dict)
        ]

        privacy_ctx = PrivacyContext(
            privacy_evaluation_run_id=str(priv_run.id),
            status=priv_run.status,
            mia_applicable=mia.get("applicable"),
            mia_roc_auc=mia.get("roc_auc"),
            mia_attack_accuracy=mia.get("attack_accuracy"),
            mia_attack_advantage=mia.get("attack_advantage"),
            mia_risk_indicator=mia.get("risk_indicator"),
            nn_applicable=nn.get("applicable"),
            nn_close_match_rate=nn.get("close_match_rate"),
            nn_exact_match_rate=nn.get("exact_match_rate"),
            nn_min_dcr=nn.get("min_dcr"),
            nn_median_dcr=nn.get("median_dcr"),
            nn_dcr_split_ratio=nn.get("dcr_split_ratio"),
            nn_risk_indicator=nn.get("risk_indicator"),
            attribute_inference=attr_findings,
            risk_indicators=priv_run.risk_indicators,
            limitations=priv_res.get("limitations") or [],
        )
    else:
        warnings.append("Privacy attack evaluation has not been run for this synthesis.")

    return ExperimentContext(
        experiment=ExperimentMetadata(
            synthesis_run_id=str(syn_run.id),
            organization_id=str(project.organization_id),
            dataset_id=str(dataset.id),
            dataset_name=dataset.name,
            dataset_version_id=str(version.id),
            dataset_version=version.version_number,
            algorithm=syn_run.algorithm,
            status=syn_run.status,
            requested_rows=syn_run.requested_rows,
            generated_rows=syn_run.generated_rows,
            parameters=syn_run.configuration or {},
        ),
        fidelity=fidelity_ctx,
        utility=utility_ctx,
        privacy=privacy_ctx,
        differential_privacy=DifferentialPrivacyContext(verified=False),
        warnings=warnings,
    )
