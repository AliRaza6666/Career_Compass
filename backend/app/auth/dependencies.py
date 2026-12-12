import uuid

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.auth.models import User
from app.core.database import get_db
from app.core.errors import AppError
from app.core.security import decode_access_token

# auto_error=False so WE control the error body/status (consistent JSON, 401).
bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Protect a route with: user: User = Depends(get_current_user)"""
    if creds is None:
        raise AppError(401, "NO_TOKEN", "Authentication required")

    try:
        payload = decode_access_token(creds.credentials)
    except jwt.ExpiredSignatureError:
        raise AppError(401, "TOKEN_EXPIRED", "Session expired. Please log in again")
    except jwt.InvalidTokenError:
        raise AppError(401, "TOKEN_INVALID", "Invalid token")

    try:
        user_id = uuid.UUID(payload["sub"])
        token_version = payload["tv"]
        if not isinstance(token_version, int) or isinstance(token_version, bool):
            raise ValueError("tv must be an integer")
    except (KeyError, ValueError, TypeError, AttributeError):
        raise AppError(401, "TOKEN_INVALID", "Invalid token")

    user = db.get(User, user_id)
    # Deleted user, or logged out (token_version bumped) => reject valid signature.
    if user is None or user.token_version != token_version:
        raise AppError(401, "SESSION_REVOKED", "Session no longer valid. Please log in again")
    return user


def require_role(*roles: str):
    """Later: Depends(require_role('admin'))"""

    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise AppError(403, "FORBIDDEN", "You do not have permission")
        return user

    return checker
