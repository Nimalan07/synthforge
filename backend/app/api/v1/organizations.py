from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Organization, OrganizationMember, User
from app.schemas.organization import (
    OrganizationCreate,
    OrganizationRead,
)

router = APIRouter(
    prefix="/organizations",
    tags=["Organizations"],
)


@router.post("/", response_model=OrganizationRead, status_code=201)
def create_organization(
    payload: OrganizationCreate,
    db: Session = Depends(get_db),
):
    user = db.get(User, payload.owner_user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=404,
            detail="Active owner user not found",
        )

    organization = Organization(
        name=payload.name.strip(),
        description=payload.description,
        created_by_user_id=user.id,
    )
    db.add(organization)
    try:
        db.flush()
        membership = OrganizationMember(
            organization_id=organization.id,
            user_id=user.id,
            role="owner",
        )
        db.add(membership)
        db.commit()
        db.refresh(organization)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Could not create organization",
        )
    return organization


@router.get("/", response_model=list[OrganizationRead])
def list_organizations(db: Session = Depends(get_db)):
    return db.scalars(
        select(Organization).order_by(Organization.created_at.desc())
    ).all()


@router.get("/{organization_id}", response_model=OrganizationRead)
def get_organization(
    organization_id: UUID,
    db: Session = Depends(get_db),
):
    organization = db.get(Organization, organization_id)
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return organization
