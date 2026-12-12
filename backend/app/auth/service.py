from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.schemas import LoginRequest, RegisterRequest
from app.core.errors import AppError
from app.core.security import hash_password, verify_password


def register_user(db: Session, data: RegisterRequest) -> User:
    # Friendly pre-check ...
    if db.scalar(select(User.id).where(User.email == data.email)):
        raise AppError(409, "EMAIL_TAKEN", "An account with this email already exists")

    # End the read-only transaction so the DB connection goes back to the pool while we
    # do the slow, memory-heavy hash (and possibly wait for a hashing slot).
    db.rollback()
    password_hash = hash_password(data.password)

    user = User(name=data.name, email=data.email, password_hash=password_hash)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # ... and the real guarantee: two simultaneous requests can both pass the
        # pre-check, but the unique index lets only one INSERT succeed.
        db.rollback()
        raise AppError(409, "EMAIL_TAKEN", "An account with this email already exists")
    return user


def authenticate_user(db: Session, data: LoginRequest) -> User:
    user = db.scalar(select(User).where(User.email == data.email))
    stored_hash = user.password_hash if user else None
    # Release the DB connection before the slow hash. commit() (not rollback()) on purpose:
    # the session uses expire_on_commit=False, so `user` stays readable afterwards.
    db.commit()
    ok = verify_password(data.password, stored_hash)
    if not user or not ok:
        # Same message + status for unknown email and wrong password.
        raise AppError(401, "INVALID_CREDENTIALS", "Invalid email or password")
    return user


def revoke_user_tokens(db: Session, user: User) -> None:
    # Atomic increment in SQL (no read-modify-write race).
    db.execute(
        update(User).where(User.id == user.id).values(token_version=User.token_version + 1)
    )
    db.commit()
