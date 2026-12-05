from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import ADMIN_ROLES, READ_ROLES, get_current_user
from app.core.database import get_db
from app.core.tenant import verify_org_membership
from app.models import Organization, OrganizationMember, User
from app.schemas.organization import (
    OrganizationCreate,
    OrganizationMemberCreate,
    OrganizationMemberRead,
    OrganizationMemberUpdate,
    OrganizationRead,
)

router = APIRouter(
    prefix="/organizations",
    tags=["Organizations"],
)


@router.post("/", response_model=OrganizationRead, status_code=201)
def create_organization(
    payload: OrganizationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    organization = Organization(
        name=payload.name.strip(),
        description=payload.description,
        created_by_user_id=current_user.id,
    )
    db.add(organization)
    try:
        db.flush()
        membership = OrganizationMember(
            organization_id=organization.id,
            user_id=current_user.id,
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
def list_organizations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(Organization)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .where(OrganizationMember.user_id == current_user.id)
        .order_by(Organization.created_at.desc())
    ).all()


@router.get("/{organization_id}", response_model=OrganizationRead)
def get_organization(
    organization_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_org_membership(db, current_user, organization_id, READ_ROLES)
    organization = db.get(Organization, organization_id)
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return organization


@router.get("/{organization_id}/members", response_model=list[OrganizationMemberRead])
def list_organization_members(
    organization_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_org_membership(db, current_user, organization_id, READ_ROLES)
    return db.scalars(
        select(OrganizationMember)
        .where(OrganizationMember.organization_id == organization_id)
        .order_by(OrganizationMember.created_at.asc())
    ).all()


@router.post(
    "/{organization_id}/members",
    response_model=OrganizationMemberRead,
    status_code=status.HTTP_201_CREATED,
)
def add_organization_member(
    organization_id: UUID,
    payload: OrganizationMemberCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    actor = verify_org_membership(db, current_user, organization_id, ADMIN_ROLES)
    if payload.role == "owner" and actor.role != "owner":
        raise HTTPException(
            status_code=403,
            detail="Only an owner can assign the owner role",
        )

    target_user = db.get(User, payload.user_id)
    if target_user is None or not target_user.is_active:
        raise HTTPException(status_code=404, detail="Active user not found")

    member = OrganizationMember(
        organization_id=organization_id,
        user_id=payload.user_id,
        role=payload.role,
    )
    db.add(member)
    try:
        db.commit()
        db.refresh(member)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="User is already a member of this organization",
        )
    return member


@router.patch(
    "/{organization_id}/members/{user_id}",
    response_model=OrganizationMemberRead,
)
def update_organization_member(
    organization_id: UUID,
    user_id: UUID,
    payload: OrganizationMemberUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    actor = verify_org_membership(db, current_user, organization_id, ADMIN_ROLES)
    member = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user_id,
        )
    )
    if member is None:
        raise HTTPException(status_code=404, detail="Organization member not found")

    if (payload.role == "owner" or member.role == "owner") and actor.role != "owner":
        raise HTTPException(
            status_code=403,
            detail="Only an owner can grant or modify the owner role",
        )

    if member.role == "owner" and payload.role != "owner":
        owner_count = db.scalar(
            select(func.count(OrganizationMember.id)).where(
                OrganizationMember.organization_id == organization_id,
                OrganizationMember.role == "owner",
            )
        )
        if (owner_count or 0) <= 1:
            raise HTTPException(
                status_code=400,
                detail="Cannot demote the last owner of an organization",
            )

    member.role = payload.role
    db.commit()
    db.refresh(member)
    return member


@router.delete(
    "/{organization_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_organization_member(
    organization_id: UUID,
    user_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    actor = verify_org_membership(db, current_user, organization_id, ADMIN_ROLES)
    member = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user_id,
        )
    )
    if member is None:
        raise HTTPException(status_code=404, detail="Organization member not found")

    if member.role == "owner":
        if actor.role != "owner":
            raise HTTPException(
                status_code=403,
                detail="Only an owner can remove an owner",
            )
        owner_count = db.scalar(
            select(func.count(OrganizationMember.id)).where(
                OrganizationMember.organization_id == organization_id,
                OrganizationMember.role == "owner",
            )
        )
        if (owner_count or 0) <= 1:
            raise HTTPException(
                status_code=400,
                detail="Cannot remove the last owner of an organization",
            )

    db.delete(member)
    db.commit()
