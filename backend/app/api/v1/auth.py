from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import (
    bearer_scheme,
    get_current_user,
    resolve_access_token_and_source,
)
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import enforce_login_rate_limit, enforce_register_rate_limit
from app.core.security import (
    create_access_token,
    decode_access_token,
    get_token_remaining_ttl_seconds,
    hash_password,
    verify_password,
)
from app.core.token_revocation import revoke_token_jti
from app.models import OrganizationMember, User
from app.schemas.auth import (
    AuthLoginRequest,
    AuthMeResponse,
    AuthRegisterRequest,
    MembershipSummary,
    TokenResponse,
)
from app.schemas.user import UserRead

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register_user(
    payload: AuthRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    enforce_register_rate_limit(request)
    user = User(
        email=payload.email.strip().lower(),
        display_name=payload.display_name.strip(),
        password_hash=hash_password(payload.password),
        is_active=True,
    )
    db.add(user)
    try:
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered",
        )
    return user


@router.post("/login", response_model=TokenResponse)
def login_user(
    payload: AuthLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    enforce_login_rate_limit(request, payload.email)
    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if (
        user is None
        or not user.password_hash
        or not verify_password(payload.password, user.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(user_id=user.id, email=user.email)
    response.set_cookie(
        key="synthforge_access_token",
        value=token,
        httponly=True,
        samesite="lax",
        secure=(settings.APP_ENV == "production"),
        max_age=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )
    return TokenResponse(access_token=token, user=UserRead.model_validate(user))


@router.post("/logout")
def logout_user(
    response: Response,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    synthforge_access_token: str | None = Cookie(default=None),
):
    token, _source = resolve_access_token_and_source(
        credentials, synthforge_access_token
    )
    if token:
        try:
            payload = decode_access_token(token)
        except HTTPException:
            payload = None
        if payload is not None:
            ttl = get_token_remaining_ttl_seconds(payload)
            revoke_token_jti(str(payload["jti"]), ttl)

    response.delete_cookie(
        key="synthforge_access_token",
        path="/",
        httponly=True,
        samesite="lax",
        secure=(settings.APP_ENV == "production"),
    )
    return {"status": "logged_out"}


@router.get("/me", response_model=AuthMeResponse)
def get_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    memberships = db.scalars(
        select(OrganizationMember).where(
            OrganizationMember.user_id == current_user.id
        )
    ).all()
    return AuthMeResponse(
        id=current_user.id,
        email=current_user.email,
        display_name=current_user.display_name,
        is_active=current_user.is_active,
        memberships=[MembershipSummary.model_validate(m) for m in memberships],
    )
