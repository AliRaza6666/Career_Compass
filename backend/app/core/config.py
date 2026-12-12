from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Only symmetric (HMAC) algorithms: we sign and verify with the same secret.
# Blocks someone setting JWT_ALGORITHM=none (or an asymmetric alg) in .env.
_ALLOWED_JWT_ALGORITHMS = {"HS256", "HS384", "HS512"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    # 24h default: mock interviews are long sessions. Logout still revokes
    # instantly because every request re-checks token_version in the database.
    jwt_expire_minutes: int = Field(default=1440, gt=0, le=60 * 24 * 7)
    # One origin, or several separated by commas:
    #   CLIENT_URL=http://localhost:5173,http://127.0.0.1:5173
    client_url: str = "http://localhost:5173"
    rate_limit_enabled: bool = True

    # Argon2 uses ~64 MiB of RAM per hash. At most this many run at once PER WORKER
    # process, so worst-case hashing memory = workers x this x 64 MiB.
    password_hash_concurrency: int = Field(default=4, ge=1, le=64)

    # Database pool, PER WORKER process. Keep
    #   workers x (db_pool_size + db_max_overflow)  <  PostgreSQL max_connections (default 100).
    db_pool_size: int = Field(default=5, ge=1, le=100)
    db_max_overflow: int = Field(default=10, ge=0, le=200)
    db_pool_timeout: int = Field(default=30, ge=1, le=300)  # seconds to wait for a free connection
    db_pool_recycle: int = Field(default=1800, ge=0)  # seconds; 0 = never recycle

    @field_validator("database_url")
    @classmethod
    def use_psycopg3_driver(cls, v: str) -> str:
        # Render/Supabase/Heroku hand out "postgres://" or "postgresql://", which
        # SQLAlchemy maps to the psycopg2 driver (not installed -> ModuleNotFoundError).
        v = v.strip()
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @field_validator("jwt_secret")
    @classmethod
    def secret_must_be_strong(cls, v: str) -> str:
        # Fail fast at startup: a weak/empty secret lets anyone forge tokens.
        if len(v) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return v

    @field_validator("jwt_algorithm")
    @classmethod
    def algorithm_allowed(cls, v: str) -> str:
        if v not in _ALLOWED_JWT_ALGORITHMS:
            raise ValueError(f"JWT_ALGORITHM must be one of {sorted(_ALLOWED_JWT_ALGORITHMS)}")
        return v

    @field_validator("client_url")
    @classmethod
    def client_url_valid(cls, v: str) -> str:
        origins = [o.strip().rstrip("/") for o in v.split(",") if o.strip()]
        if not origins:
            raise ValueError("CLIENT_URL must contain at least one origin")
        if any(o == "*" or not o.startswith(("http://", "https://")) for o in origins):
            raise ValueError("CLIENT_URL must be explicit http(s) origins, never '*'")
        return ",".join(origins)

    @property
    def cors_origins(self) -> list[str]:
        return self.client_url.split(",")


@lru_cache
def get_settings() -> Settings:
    return Settings()
