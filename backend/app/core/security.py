import threading
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

_hasher = PasswordHasher()  # Argon2id with library-default (OWASP-aligned) params

# Each Argon2 hash needs ~64 MiB. 40 simultaneous logins would need ~2.5 GiB, so only a
# few may hash at once (per worker process); the rest wait their turn. Total time is
# about the same, peak memory is a fraction.
_hash_slots = threading.BoundedSemaphore(get_settings().password_hash_concurrency)

# Verified when the email doesn't exist, so "unknown email" and "wrong password"
# take about the same time (prevents timing-based account enumeration).
_DUMMY_HASH = _hasher.hash("timing-attack-dummy-password")


def hash_password(plain: str) -> str:
    with _hash_slots:
        return _hasher.hash(plain)


def verify_password(plain: str, hashed: str | None) -> bool:
    try:
        with _hash_slots:
            ok = _hasher.verify(hashed or _DUMMY_HASH, plain)
        return ok and hashed is not None
    except (VerificationError, InvalidHashError):
        return False


def create_access_token(user_id: str, token_version: int) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "tv": token_version,  # bump on logout to revoke all issued tokens
        "iat": now,
        "exp": now + timedelta(minutes=s.jwt_expire_minutes),
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    """Raises jwt.ExpiredSignatureError / jwt.InvalidTokenError."""
    s = get_settings()
    # algorithms is pinned: blocks the "alg: none" / algorithm-swap attacks.
    return jwt.decode(
        token,
        s.jwt_secret,
        algorithms=[s.jwt_algorithm],
        options={"require": ["exp", "sub", "tv"]},
    )
