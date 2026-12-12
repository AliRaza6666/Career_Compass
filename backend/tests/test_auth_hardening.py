"""Extra edge cases found while reviewing the auth module.

Several of these (NUL byte, concurrent register) behave differently on PostgreSQL
than on SQLite, so run the suite against Postgres too (see README).
"""
import threading
import uuid

import jwt
import pytest
from pydantic import ValidationError

from app.auth.dependencies import require_role
from app.auth.models import User
from app.auth.router import limiter
from app.core.config import Settings
from app.core.errors import AppError
from tests.conftest import IS_SQLITE
from tests.test_auth import auth, login, register

SECRET = "x" * 64  # same secret conftest gives the app


def forge(**claims):
    return jwt.encode({"exp": 9999999999, **claims}, SECRET, algorithm="HS256")


# ---------- Name: control characters (NUL -> HTTP 500 on PostgreSQL) ----------
@pytest.mark.parametrize("bad", ["Ali\u0000Raza", "Ali\nRaza", "Ali\tRaza", "\u0007Ali"])
def test_name_with_control_chars_rejected(client, bad):
    r = register(client, name=bad)
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("ok", ["علی رضا", "Ali\u200cRaza", "José Núñez", "Ali 😀", "李小龍"])
def test_real_world_names_accepted(client, ok):
    r = register(client, name=ok)
    assert r.status_code == 201 and r.json()["data"]["user"]["name"] == ok


def test_nul_in_password_does_not_crash(client):
    # Passwords are only hashed, never stored, so this must not be a 500.
    assert register(client, password="Pass\u00001234").status_code in (201, 422)


# ---------- Boundaries ----------
def test_length_boundaries(client):
    assert register(client, name="Al", email="a@x.com", password="Passw0rd").status_code == 201
    assert register(client, name="x" * 50, email="b@x.com", password=("a1" * 64)).status_code == 201
    assert register(client, name="x" * 51, email="c@x.com").status_code == 422
    assert register(client, name="Al", email="d@x.com", password=("a1" * 64) + "z").status_code == 422


def test_email_stored_lowercase_and_trimmed(client):
    register(client, email="  MiXeD@X.Com ")
    from sqlalchemy import select

    with client.session_factory() as db:
        assert db.scalar(select(User.email)) == "mixed@x.com"


# ---------- Token claim edge cases (must be 401, never 500) ----------
def test_stale_token_version_rejected(client):
    uid = register(client).json()["data"]["user"]["id"]
    r = client.get("/api/auth/me", headers=auth(forge(sub=uid, tv=99)))
    assert r.status_code == 401 and r.json()["code"] == "SESSION_REVOKED"


def test_token_missing_tv_is_401(client):
    uid = register(client).json()["data"]["user"]["id"]
    assert client.get("/api/auth/me", headers=auth(forge(sub=uid))).status_code == 401


@pytest.mark.parametrize("tv", ["0", None, 0.5, True, [0]])
def test_token_with_wrong_tv_type_is_401(client, tv):
    uid = register(client).json()["data"]["user"]["id"]
    r = client.get("/api/auth/me", headers=auth(forge(sub=uid, tv=tv)))
    assert r.status_code == 401 and r.json()["success"] is False


def test_sub_not_a_uuid(client):
    r = client.get("/api/auth/me", headers=auth(forge(sub="abc", tv=0)))
    assert r.status_code == 401 and r.json()["code"] == "TOKEN_INVALID"


def test_token_for_nonexistent_user(client):
    r = client.get("/api/auth/me", headers=auth(forge(sub=str(uuid.uuid4()), tv=0)))
    assert r.status_code == 401


def test_token_with_wrong_algorithm_family_rejected(client):
    uid = register(client).json()["data"]["user"]["id"]
    t = jwt.encode({"sub": uid, "tv": 0, "exp": 9999999999}, SECRET, algorithm="HS512")
    assert client.get("/api/auth/me", headers=auth(t)).status_code == 401  # app pins HS256


def test_empty_and_odd_authorization_headers(client):
    for h in ("", "Bearer", "Bearer ", "bearer", "Token abc"):
        r = client.get("/api/auth/me", headers={"Authorization": h})
        assert r.status_code == 401, h


def test_logout_twice_second_is_401(client):
    t = register(client).json()["data"]["token"]
    assert client.post("/api/auth/logout", headers=auth(t)).status_code == 200
    assert client.post("/api/auth/logout", headers=auth(t)).status_code == 401


def test_logout_one_session_logs_out_all_sessions(client):
    # Documented behaviour: token_version is per user, not per device.
    a = register(client).json()["data"]["token"]
    b = login(client).json()["data"]["token"]
    client.post("/api/auth/logout", headers=auth(a))
    assert client.get("/api/auth/me", headers=auth(b)).status_code == 401


# ---------- Role guard ----------
def test_require_role_blocks_and_allows():
    guard = require_role("admin")
    with pytest.raises(AppError) as e:
        guard(user=User(role="user"))
    assert e.value.status_code == 403
    assert guard(user=User(role="admin")).role == "admin"


# ---------- Error format ----------
def test_401_has_www_authenticate_header(client):
    r = client.get("/api/auth/me")
    assert r.headers.get("www-authenticate") == "Bearer"


def test_unexpected_error_is_generic_json_500(client):
    from app.core.database import get_db
    from app.main import app

    def boom():
        raise RuntimeError("secret internals: password=hunter2")
        yield  # pragma: no cover

    app.dependency_overrides[get_db] = boom
    r = client.get("/api/auth/me", headers=auth(forge(sub=str(uuid.uuid4()), tv=0)))
    assert r.status_code == 500
    assert r.json() == {"success": False, "code": "SERVER_ERROR", "message": "Something went wrong"}
    assert "hunter2" not in r.text and "Traceback" not in r.text


def test_wrong_method_is_json(client):
    r = client.get("/api/auth/login")
    assert r.status_code == 405 and r.json()["success"] is False


def test_rate_limit_response_has_retry_after(client):
    limiter.enabled = True
    limiter.reset()
    try:
        rs = [login(client) for _ in range(12)]
        hit = next(r for r in rs if r.status_code == 429)
        assert hit.headers["retry-after"] == "60"
        assert hit.json()["code"] == "RATE_LIMITED"
    finally:
        limiter.enabled = False
        limiter.reset()


# ---------- CORS ----------
def test_cors_allows_configured_origins_only(client):
    for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
        r = client.options(
            "/api/auth/login",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,authorization",
            },
        )
        assert r.status_code == 200
        assert r.headers["access-control-allow-origin"] == origin
    evil = client.options(
        "/api/auth/login",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in evil.headers


# ---------- Settings validation ----------
def _settings(**over):
    base = dict(database_url="sqlite://", jwt_secret="s" * 40)
    return Settings(_env_file=None, **{**base, **over})


def test_config_rejects_weak_secret_and_bad_algorithm():
    for bad in ({"jwt_secret": "CHANGE_ME"}, {"jwt_algorithm": "none"}, {"jwt_algorithm": "RS256"},
                {"jwt_expire_minutes": 0}, {"client_url": "*"}, {"client_url": "localhost:5173"}):
        with pytest.raises(ValidationError):
            _settings(**bad)


def test_config_normalizes_postgres_urls_and_origins():
    assert _settings(database_url="postgres://u:p@h/db").database_url == "postgresql+psycopg://u:p@h/db"
    assert _settings(database_url="postgresql://u:p@h/db").database_url == "postgresql+psycopg://u:p@h/db"
    s = _settings(client_url="http://a.com/, http://b.com")
    assert s.cors_origins == ["http://a.com", "http://b.com"]  # trailing slash would never match


# ---------- Concurrency (PostgreSQL only) ----------
@pytest.mark.skipif(IS_SQLITE, reason="needs real PostgreSQL concurrency")
def test_concurrent_duplicate_register_exactly_one_wins(client):
    from app.auth import service
    from app.auth.schemas import RegisterRequest

    n = 8
    results, barrier = [], threading.Barrier(n)

    def worker():
        data = RegisterRequest(name="Race", email="race@x.com", password="Pass1234")
        with client.session_factory() as db:
            barrier.wait()
            try:
                service.register_user(db, data)
                results.append("ok")
            except AppError as e:
                results.append(e.code)
            except Exception as e:  # any other exception type is a bug
                results.append(type(e).__name__)

    threads = [threading.Thread(target=worker) for _ in range(n)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results.count("ok") == 1, results
    assert results.count("EMAIL_TAKEN") == n - 1, results


@pytest.mark.skipif(IS_SQLITE, reason="needs real PostgreSQL concurrency")
def test_concurrent_logout_is_safe(client):
    from sqlalchemy import select

    token = register(client).json()["data"]["token"]
    codes, barrier = [], threading.Barrier(5)

    def worker():
        barrier.wait()
        codes.append(client.post("/api/auth/logout", headers=auth(token)).status_code)

    ts = [threading.Thread(target=worker) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert all(c in (200, 401) for c in codes), codes  # never a 500
    with client.session_factory() as db:
        assert db.scalar(select(User.token_version)) >= 1
