import os

TEST_DB_URL = os.getenv("TEST_DATABASE_URL", "sqlite://")
os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ["JWT_SECRET"] = "x" * 64
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["PASSWORD_HASH_CONCURRENCY"] = "2"
os.environ["CLIENT_URL"] = "http://localhost:5173,http://127.0.0.1:5173"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app

IS_SQLITE = TEST_DB_URL.startswith("sqlite")
if not IS_SQLITE:
    # Safety: the fixture below drops ALL tables.
    assert (make_url(TEST_DB_URL).database or "").endswith("_test"), \
        "TEST_DATABASE_URL must point at a database whose name ends with _test"


@pytest.fixture(scope="session")
def engine():
    if IS_SQLITE:
        return create_engine(TEST_DB_URL, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    return create_engine(TEST_DB_URL, pool_pre_ping=True)


@pytest.fixture()
def client(engine):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    c = TestClient(app, raise_server_exceptions=False)
    c.session_factory = Session
    yield c
    app.dependency_overrides.clear()
