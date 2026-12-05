from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.tenant import get_user_organization_ids
from app.models import OrganizationMember, User
from app.schemas.user import UserCreate, UserRead

router = APIRouter(prefix="/users", tags=["Users"])


@router.post("/", response_model=UserRead, status_code=201)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
):
    user = User(
        email=payload.email.strip().lower(),
        display_name=payload.display_name.strip(),
    )
    db.add(user)
    try:
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Email already registered",
        )
    return user


@router.get("/", response_model=list[UserRead])
def list_users(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_ids = get_user_organization_ids(db, current_user.id)
    if not org_ids:
        return [current_user]
    return db.scalars(
        select(User)
        .distinct()
        .outerjoin(OrganizationMember, OrganizationMember.user_id == User.id)
        .where(
            (User.id == current_user.id)
            | (OrganizationMember.organization_id.in_(org_ids))
        )
        .order_by(User.created_at.desc())
    ).all()


@router.get("/{user_id}", response_model=UserRead)
def get_user(
    user_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id != current_user.id:
        org_ids = get_user_organization_ids(db, current_user.id)
        shared = (
            db.scalar(
                select(OrganizationMember).where(
                    OrganizationMember.user_id == user_id,
                    OrganizationMember.organization_id.in_(org_ids),
                )
            )
            if org_ids
            else None
        )
        if shared is None:
            raise HTTPException(status_code=403, detail="Access denied")
    return user
