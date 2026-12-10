import uuid

from fastapi import Cookie, Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.core.token_revocation import is_token_jti_revoked
from app.models import OrganizationMember, User

VALID_ROLES = ("owner", "admin", "member", "viewer")
READ_ROLES = ("owner", "admin", "member", "viewer")
WRITE_ROLES = ("owner", "admin", "member")
ADMIN_ROLES = ("owner", "admin")

bearer_scheme = HTTPBearer(auto_error=False)


def resolve_access_token_and_source(
    credentials: HTTPAuthorizationCredentials | None,
    synthforge_access_token: str | None,
) -> tuple[str | None, str | None]:
    """Resolve active access token with Bearer taking precedence over cookie."""
    if (
        credentials is not None
        and credentials.scheme.lower() == "bearer"
        and credentials.credentials
    ):
        return credentials.credentials, "bearer"
    if synthforge_access_token:
        return synthforge_access_token, "cookie"
    return None, None


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    synthforge_access_token: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> User:
    token, _source = resolve_access_token_and_source(
        credentials, synthforge_access_token
    )

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(token)
    if is_token_jti_revoked(str(payload["jti"])):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user_id = uuid.UUID(str(payload["sub"]))
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user identifier in token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Inactive or nonexistent user",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_current_membership(
    organization_id: uuid.UUID | None = None,
    x_organization_id: str | None = Header(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationMember:
    target_org_id = organization_id
    if target_org_id is None and x_organization_id:
        try:
            target_org_id = uuid.UUID(x_organization_id.strip())
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid X-Organization-Id header",
            )

    if target_org_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Organization context is required",
        )

    membership = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == target_org_id,
            OrganizationMember.user_id == current_user.id,
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not a member of this organization",
        )
    return membership


def require_roles(*allowed_roles: str):
    """Dependency factory enforcing RBAC against OrganizationMember.role."""
    allowed = set(allowed_roles)

    def _role_checker(
        membership: OrganizationMember = Depends(get_current_membership),
    ) -> OrganizationMember:
        if membership.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions; required one of {sorted(allowed)}",
            )
        return membership

    return _role_checker
