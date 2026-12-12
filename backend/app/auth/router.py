from fastapi import APIRouter, Depends, Request, status
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy.orm import Session

from app.auth import service
from app.auth.dependencies import get_current_user
from app.auth.models import User
from app.auth.schemas import (
    AuthData,
    AuthResponse,
    LoginRequest,
    MeResponse,
    MessageResponse,
    RegisterRequest,
    UserOut,
)
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import create_access_token

router = APIRouter(prefix="/api/auth", tags=["Auth"])

# Brute-force protection (per client IP). In-memory: fine for a single process;
# use Redis storage if you scale to several workers.
limiter = Limiter(
    key_func=get_remote_address,
    enabled=get_settings().rate_limit_enabled,
)

# NOTE: these are plain `def` (not `async def`) on purpose. Argon2 hashing and the
# sync DB driver block; FastAPI runs `def` endpoints in a threadpool so they don't
# freeze the event loop for other users.


def _auth_response(user: User, message: str) -> AuthResponse:
    token = create_access_token(str(user.id), user.token_version)
    return AuthResponse(
        message=message, data=AuthData(user=UserOut.model_validate(user), token=token)
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
def register(request: Request, body: RegisterRequest, db: Session = Depends(get_db)):
    user = service.register_user(db, body)
    return _auth_response(user, "Registration successful")


@router.post("/login", response_model=AuthResponse)
@limiter.limit("10/minute")
def login(request: Request, body: LoginRequest, db: Session = Depends(get_db)):
    user = service.authenticate_user(db, body)
    return _auth_response(user, "Login successful")


@router.get("/me", response_model=MeResponse)
def me(user: User = Depends(get_current_user)):
    return MeResponse(data={"user": UserOut.model_validate(user)})


@router.post("/logout", response_model=MessageResponse)
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    service.revoke_user_tokens(db, user)
    return MessageResponse(message="Logged out successfully")
