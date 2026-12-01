from collections.abc import Callable
import uuid

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.identity import Membership, MembershipRole
from app.schemas.auth import RequestContext

bearer_scheme = HTTPBearer(auto_error=False)


# Validate Bearer JWT, confirm active DB membership, and build RequestContext.
def get_current_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> RequestContext:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authentication credentials",
        )

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(payload["sub"])
        agency_id = uuid.UUID(payload["agency_id"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )

    # Check live DB state so deactivated members lose access immediately.
    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == user_id,
            Membership.agency_id == agency_id,
            Membership.is_active.is_(True),
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Membership is inactive or does not exist",
        )

    return RequestContext(
        user_id=membership.user_id,
        agency_id=membership.agency_id,
        role=membership.role,
        client_id=membership.client_id,
    )


# Enforce role-based access control on route handlers.
def require_roles(*allowed_roles: MembershipRole) -> Callable[[RequestContext], RequestContext]:
    def role_checker(ctx: RequestContext = Depends(get_current_context)) -> RequestContext:
        if ctx.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this action",
            )
        return ctx

    return role_checker