from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import READ_ROLES, WRITE_ROLES, get_current_user
from app.core.database import get_db
from app.core.tenant import verify_org_membership
from app.models import Project, User
from app.schemas.project import ProjectCreate, ProjectRead

router = APIRouter(
    prefix="/organizations/{organization_id}/projects",
    tags=["Projects"],
)


@router.post("/", response_model=ProjectRead, status_code=201)
def create_project(
    organization_id: UUID,
    payload: ProjectCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_org_membership(db, current_user, organization_id, WRITE_ROLES)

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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_org_membership(db, current_user, organization_id, READ_ROLES)

    return db.scalars(
        select(Project)
        .where(Project.organization_id == organization_id)
        .order_by(Project.created_at.desc())
    ).all()
