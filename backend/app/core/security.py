from datetime import datetime, timedelta, timezone
import uuid

import bcrypt
import jwt

from app.core.config import settings
from app.models.identity import MembershipRole


# Hash a plaintext password using bcrypt with a random salt.
def hash_password(plain_password: str) -> str:
    if not plain_password:
        raise ValueError("Password must not be empty")
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


# Verify a plaintext password against a stored bcrypt hash.
def verify_password(plain_password: str, password_hash: str) -> bool:
    if not plain_password or not password_hash:
        return False
    return bcrypt.checkpw(
        plain_password.encode("utf-8"),
        password_hash.encode("utf-8"),
    )


# Create an agency-scoped JWT containing user identity, tenant, and role claims.
def create_access_token(
    user_id: uuid.UUID,
    agency_id: uuid.UUID,
    role: MembershipRole,
    client_id: uuid.UUID | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    payload = {
        "sub": str(user_id),
        "agency_id": str(agency_id),
        "role": role.value,
        "client_id": str(client_id) if client_id else None,
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(
        payload,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


# Decode and validate a JWT; raises jwt.InvalidTokenError if expired or tampered.
def decode_access_token(token: str) -> dict:
    return jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
    )