"""Protections that only matter under load: bounded hashing memory, DB pool hygiene."""
import threading
import time

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.core import security
from app.core.config import Settings, get_settings
from app.core.database import engine_kwargs, get_db
from app.main import app
from tests.conftest import IS_SQLITE
from tests.test_auth import auth, login, register


def _settings(**over):
    base = dict(database_url="postgresql+psycopg://u:p@h/db", jwt_secret="s" * 40)
    return Settings(_env_file=None, **{**base, **over})


# ---------- Hashing concurrency cap ----------
def test_hashing_never_exceeds_concurrency_cap(monkeypatch):
    cap = get_settings().password_hash_concurrency
    state = {"now": 0, "max": 0}
    lock = threading.Lock()

    class FakeHasher:
        def hash(self, _):
            with lock:
                state["now"] += 1
                state["max"] = max(state["max"], state["now"])
            time.sleep(0.03)
            with lock:
                state["now"] -= 1
            return "h"

    monkeypatch.setattr(security, "_hasher", FakeHasher())
    threads = [threading.Thread(target=security.hash_password, args=("x",)) for _ in range(25)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert 1 <= state["max"] <= cap, state


def test_cap_is_released_after_an_exception(monkeypatch):
    class Boom:
        def verify(self, *_):
            raise RuntimeError("boom")

    monkeypatch.setattr(security, "_hasher", Boom())
    for _ in range(get_settings().password_hash_concurrency + 3):  # more tries than slots
        with pytest.raises(RuntimeError):
            security.verify_password("x", "hash")


def test_unknown_email_still_verifies_dummy_hash_and_is_false():
    assert security.verify_password("anything", None) is False


# ---------- DB connection must NOT be held while hashing ----------
@pytest.mark.skipif(IS_SQLITE, reason="needs a real connection pool (PostgreSQL)")
def test_db_connection_released_during_hashing(client, engine, monkeypatch):
    import app.auth.service as svc

    seen = {}
    real_hash, real_verify = svc.hash_password, svc.verify_password

    def spy_hash(p):
        seen["register"] = engine.pool.checkedout()
        return real_hash(p)

    def spy_verify(p, h):
        seen["login"] = engine.pool.checkedout()
        return real_verify(p, h)

    monkeypatch.setattr(svc, "hash_password", spy_hash)
    monkeypatch.setattr(svc, "verify_password", spy_verify)
    assert register(client).status_code == 201
    assert login(client).status_code == 200
    assert seen == {"register": 0, "login": 0}, seen


def test_login_still_works_after_early_connection_release(client):
    # user attributes must stay readable after the early commit() (expire_on_commit=False)
    register(client)
    r = login(client)
    assert r.status_code == 200 and r.json()["data"]["user"]["email"] == "m@x.com"


def test_failed_register_precheck_does_not_leave_session_dirty(client):
    assert register(client).status_code == 201
    assert register(client).status_code == 409
    assert register(client, email="other@x.com").status_code == 201


# ---------- DB overload / outage -> 503, never a raw 500 ----------
@pytest.mark.parametrize(
    "exc",
    [PoolTimeoutError("QueuePool limit of size 5 overflow 10 reached"),
     OperationalError("SELECT 1", {}, Exception("connection refused: host=10.0.0.5 password=hunter2"))],
)
def test_database_unavailable_is_503_without_internals(client, exc):
    def broken():
        raise exc
        yield  # pragma: no cover

    app.dependency_overrides[get_db] = broken
    r = client.post("/api/auth/login", json={"email": "m@x.com", "password": "Pass1234"})
    assert r.status_code == 503 and r.json()["code"] == "SERVICE_UNAVAILABLE"
    assert r.headers["retry-after"] == "5"
    assert "hunter2" not in r.text and "10.0.0.5" not in r.text


# ---------- Settings ----------
def test_engine_kwargs_for_postgres_and_sqlite():
    pg = engine_kwargs(_settings(db_pool_size=7, db_max_overflow=3, db_pool_timeout=9, db_pool_recycle=60))
    assert pg == {"pool_pre_ping": True, "pool_size": 7, "max_overflow": 3, "pool_timeout": 9, "pool_recycle": 60}
    assert engine_kwargs(_settings(database_url="sqlite://")) == {"pool_pre_ping": True}


@pytest.mark.parametrize(
    "bad",
    [{"password_hash_concurrency": 0}, {"password_hash_concurrency": 1000},
     {"db_pool_size": 0}, {"db_max_overflow": -1}, {"db_pool_timeout": 0}],
)
def test_pool_and_hash_settings_are_bounded(bad):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _settings(**bad)
