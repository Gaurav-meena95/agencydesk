from datetime import datetime, timedelta, timezone
import secrets

from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.identity import (
    Client,
    Invite,
    InviteStatus,
    Membership,
    User,
)
from app.schemas.auth import RequestContext
from app.schemas.invite import (
    InviteAcceptRequest,
    InviteAcceptResponse,
    InviteCreateRequest,
)

INVITE_TTL_HOURS = 72


# Create or atomically refresh a pending invite using PostgreSQL ON CONFLICT.
def create_or_resend_invite(
    db: Session,
    ctx: RequestContext,
    payload: InviteCreateRequest,
) -> Invite:
    if payload.client_id is not None:
        client = db.scalar(
            select(Client).where(
                Client.id == payload.client_id,
                Client.agency_id == ctx.agency_id,
            )
        )
        if client is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Client not found",
            )

    # Block inviting a user who already holds an active membership in this agency.
    existing_active = db.scalar(
        select(Membership)
        .join(User, User.id == Membership.user_id)
        .where(
            Membership.agency_id == ctx.agency_id,
            Membership.is_active.is_(True),
            func.lower(User.email) == payload.email,
        )
    )
    if existing_active is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already an active member of this agency",
        )

    new_token = secrets.token_urlsafe(32)
    new_expires_at = datetime.now(timezone.utc) + timedelta(hours=INVITE_TTL_HOURS)

    stmt = (
        pg_insert(Invite)
        .values(
            agency_id=ctx.agency_id,
            email=payload.email,
            role=payload.role,
            client_id=payload.client_id,
            token=new_token,
            status=InviteStatus.PENDING,
            expires_at=new_expires_at,
        )
        .on_conflict_do_update(
            index_elements=["agency_id", func.lower(Invite.email)],
            index_where=text("status = 'pending'"),
            set_={
                "token": new_token,
                "role": payload.role,
                "client_id": payload.client_id,
                "expires_at": new_expires_at,
            },
        )
        .returning(Invite)
    )

    invite = db.scalars(stmt).one()
    db.commit()
    db.refresh(invite)
    return invite


# Accept an invite atomically using SELECT ... FOR UPDATE to prevent double-accept races.
def accept_invite(db: Session, payload: InviteAcceptRequest) -> InviteAcceptResponse:
    invite = db.scalar(
        select(Invite)
        .where(Invite.token == payload.token)
        .with_for_update()
    )
    if invite is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invite not found",
        )

    if invite.status != InviteStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invite has already been accepted or revoked",
        )

    if invite.expires_at < datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invite has expired",
        )

    invite.status = InviteStatus.ACCEPTED

    normalized_email = invite.email.strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == normalized_email))
    if user is None:
        if not payload.password or not payload.full_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="password and full_name are required for new users",
            )
        user = User(
            email=normalized_email,
            password_hash=hash_password(payload.password),
            full_name=payload.full_name.strip(),
        )
        db.add(user)
        db.flush()

    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == user.id,
            Membership.agency_id == invite.agency_id,
        )
    )
    if membership is None:
        membership = Membership(
            user_id=user.id,
            agency_id=invite.agency_id,
            role=invite.role,
            client_id=invite.client_id,
            is_active=True,
        )
        db.add(membership)
    elif not membership.is_active:
        # Reactivate a previously removed member with the newly invited role.
        membership.is_active = True
        membership.role = invite.role
        membership.client_id = invite.client_id
    else:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already an active member of this agency",
        )

    db.commit()
    return InviteAcceptResponse(
        user_id=user.id,
        agency_id=membership.agency_id,
        role=membership.role,
        client_id=membership.client_id,
    )
