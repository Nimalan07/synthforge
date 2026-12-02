from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Organization, Project
from app.schemas.project import ProjectCreate, ProjectRead

router = APIRouter(
    prefix="/organizations/{organization_id}/projects",
    tags=["Projects"],
)


@router.post("/", response_model=ProjectRead, status_code=201)
def create_project(
    organization_id: UUID,
    payload: ProjectCreate,
    db: Session = Depends(get_db),
):
    organization = db.get(Organization, organization_id)
    if organization is None:
        raise HTTPException(
            status_code=404,
            detail="Organization not found",
        )

    project = Project(
        organization_id=organization_id,
        name=payload.name.strip(),
        description=payload.description,
    )
    db.add(project)
    try:
        db.commit()
        db.refresh(project)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Project name already exists in this organization",
        )
    return project


@router.get("/", response_model=list[ProjectRead])
def list_projects(
    organization_id: UUID,
    db: Session = Depends(get_db),
):
    organization = db.get(Organization, organization_id)
    if organization is None:
        raise HTTPException(
            status_code=404,
            detail="Organization not found",
        )

    return db.scalars(
        select(Project)
        .where(Project.organization_id == organization_id)
        .order_by(Project.created_at.desc())
    ).all()
