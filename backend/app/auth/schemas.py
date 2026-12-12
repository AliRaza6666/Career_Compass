import unicodedata
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
)

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=50)]


def _normalize_email(v: str) -> str:
    return v.strip().lower()  # Ali@X.com and ali@x.com must be the same account


def _no_control_chars(v: str) -> str:
    # Category "Cc" = NUL, newline, tab, ... PostgreSQL cannot store NUL at all
    # (-> HTTP 500), and newlines break logs/emails. We deliberately do NOT block
    # category "Cf": Urdu/Persian names legitimately use the zero-width non-joiner.
    if any(unicodedata.category(c) == "Cc" for c in v):
        raise ValueError("Name contains invalid characters")
    return v


class RegisterRequest(BaseModel):
    name: Name
    email: EmailStr = Field(max_length=254)
    # Not stripped: spaces may be intentional. Max 128 chars stops huge-input DoS
    # against the (deliberately slow) hash function.
    password: str = Field(min_length=8, max_length=128)

    @field_validator("name", mode="after")
    @classmethod
    def clean_name(cls, v: str) -> str:
        return _no_control_chars(v)

    @field_validator("email", mode="after")
    @classmethod
    def lower_email(cls, v: str) -> str:
        return _normalize_email(v)

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if not any(c.isalpha() for c in v):
            raise ValueError("Password must contain at least one letter")
        if not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one number")
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    # No strength rules on login: old accounts must not be locked out if the
    # policy changes. We only need it to be a non-empty, bounded string.
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email", mode="after")
    @classmethod
    def lower_email(cls, v: str) -> str:
        return _normalize_email(v)


class UserOut(BaseModel):
    # Explicit response model: password_hash/token_version can never leak.
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: EmailStr
    role: str
    created_at: datetime


class AuthData(BaseModel):
    user: UserOut
    token: str
    token_type: str = "bearer"


class AuthResponse(BaseModel):
    success: bool = True
    message: str
    data: AuthData


class MeResponse(BaseModel):
    success: bool = True
    data: dict[str, UserOut]


class MessageResponse(BaseModel):
    success: bool = True
    message: str
