from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.middleware import SlowAPIMiddleware

from app.auth import models  # noqa: F401  (registers tables on Base.metadata)
from app.auth.router import limiter
from app.auth.router import router as auth_router
from app.core.config import get_settings
from app.core.database import engine
from app.core.errors import register_exception_handlers
from app.core.migrations import assert_database_is_current


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Schema is managed by Alembic (run `alembic upgrade head` ONCE per deploy, before
    # starting workers). create_all() here made parallel workers race and crash.
    assert_database_is_current(engine)
    yield


settings = get_settings()
app = FastAPI(title="Career Compass API", version="1.0.0", lifespan=lifespan)
app.state.limiter = limiter

app.add_middleware(SlowAPIMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
register_exception_handlers(app)

app.include_router(auth_router)


@app.get("/api/health", tags=["Health"])
def health():
    return {"success": True, "message": "OK"}
