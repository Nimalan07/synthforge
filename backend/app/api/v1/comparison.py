import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.auth import READ_ROLES, get_current_user
from app.core.database import get_db
from app.core.tenant import authorize_dataset_version
from app.models import User
from app.schemas.comparison import ComparisonResponse
from app.services.comparison_service import compare_version_experiments

router = APIRouter(tags=["Experiment Comparison"])


@router.get(
    "/datasets/{dataset_id}/versions/{version_number}/compare",
    response_model=ComparisonResponse,
)
def compare_experiments(
    dataset_id: uuid.UUID,
    version_number: int,
    privacy_axis: str = Query(default="mia_roc_auc"),
    algorithm: str | None = Query(default=None),
    run_ids: list[uuid.UUID] | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_dataset_version(db, current_user, dataset_id, version_number, READ_ROLES)
    return compare_version_experiments(
        dataset_id=dataset_id,
        version_number=version_number,
        privacy_axis=privacy_axis,
        algorithm=algorithm,
        run_ids=run_ids,
        db=db,
    )
