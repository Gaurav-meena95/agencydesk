from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, verify_password
from app.models.identity import Agency, Membership, MembershipRole, User
from app.schemas.auth import AgencyOption, LoginRequest, LoginResponse


# Authenticate a user against a specific portal role set and resolve agency scope.
def authenticate_user(
    db: Session,
    payload: LoginRequest,
    allowed_roles: tuple[MembershipRole, ...],
) -> LoginResponse:
    user = db.scalar(
        select(User).where(func.lower(User.email) == payload.email)
    )
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    rows = db.execute(
        select(Membership, Agency)
        .join(Agency, Agency.id == Membership.agency_id)
        .where(
            Membership.user_id == user.id,
            Membership.is_active.is_(True),
            Membership.role.in_(allowed_roles),
        )
        .order_by(Agency.slug.asc())
    ).all()

    if not rows:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No active membership found for this login portal",
        )

    if payload.agency_slug:
        selected = next(
            (row for row in rows if row.Agency.slug == payload.agency_slug),
            None,
        )
        if selected is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User does not have active access to the requested agency",
            )
        membership, agency = selected.Membership, selected.Agency
    elif len(rows) == 1:
        membership, agency = rows[0].Membership, rows[0].Agency
    else:
        return LoginResponse(
            requires_agency_selection=True,
            agencies=[
                AgencyOption(
                    agency_id=row.Agency.id,
                    agency_name=row.Agency.name,
                    agency_slug=row.Agency.slug,
                    role=row.Membership.role,
                    client_id=row.Membership.client_id,
                )
                for row in rows
            ],
        )

    token = create_access_token(
        user_id=user.id,
        agency_id=agency.id,
        role=membership.role,
        client_id=membership.client_id,
    )
    return LoginResponse(
        requires_agency_selection=False,
        access_token=token,
        agency_id=agency.id,
        role=membership.role,
        client_id=membership.client_id,
    )