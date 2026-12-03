import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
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
    db: Session = Depends(get_db),
):
    return compare_version_experiments(
        dataset_id=dataset_id,
        version_number=version_number,
        privacy_axis=privacy_axis,
        algorithm=algorithm,
        run_ids=run_ids,
        db=db,
    )
