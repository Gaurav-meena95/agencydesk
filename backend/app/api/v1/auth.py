from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.identity import MembershipRole
from app.schemas.auth import LoginRequest, LoginResponse
from app.services.auth_service import authenticate_user

router = APIRouter(prefix="/auth", tags=["auth"])


# Staff login endpoint for agency_admin and agency_member roles.
@router.post("/staff/login", response_model=LoginResponse)
def staff_login(
    payload: LoginRequest,
    db: Session = Depends(get_db),
) -> LoginResponse:
    return authenticate_user(
        db=db,
        payload=payload,
        allowed_roles=(MembershipRole.AGENCY_ADMIN, MembershipRole.AGENCY_MEMBER),
    )


# Client portal login endpoint restricted to client_user role.
@router.post("/client/login", response_model=LoginResponse)
def client_login(
    payload: LoginRequest,
    db: Session = Depends(get_db),
) -> LoginResponse:
    return authenticate_user(
        db=db,
        payload=payload,
        allowed_roles=(MembershipRole.CLIENT_USER,),
    )