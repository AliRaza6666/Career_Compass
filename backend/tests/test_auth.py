import jwt
from sqlalchemy import select

from app.auth.models import User
from app.auth.router import limiter

VALID = {"name": "Mohsin", "email": "m@x.com", "password": "Pass1234"}


def register(client, **over):
    return client.post("/api/auth/register", json={**VALID, **over})


def login(client, email="m@x.com", password="Pass1234"):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def auth(token):
    return {"Authorization": f"Bearer {token}"}


# ---------- Registration ----------
def test_register_success_hides_secrets(client):
    r = register(client)
    assert r.status_code == 201
    body = r.json()
    assert body["success"] and body["data"]["token"]
    user = body["data"]["user"]
    assert user["email"] == "m@x.com" and user["role"] == "user"
    assert "password_hash" not in user and "token_version" not in user


def test_password_stored_hashed(client):
    register(client)
    with client.session_factory() as db:
        u = db.scalar(select(User))
        assert u.password_hash != "Pass1234"
        assert u.password_hash.startswith("$argon2id$")


def test_duplicate_email_rejected(client):
    assert register(client).status_code == 201
    r = register(client)
    assert r.status_code == 409 and r.json()["code"] == "EMAIL_TAKEN"


def test_duplicate_email_case_and_space_insensitive(client):
    register(client)
    r = register(client, email="  M@X.COM ")
    assert r.status_code == 409


def test_register_empty_body(client):
    r = client.post("/api/auth/register", json={})
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert {e["field"] for e in body["errors"]} == {"name", "email", "password"}


def test_register_invalid_fields(client):
    for over in (
        {"email": "not-an-email"},
        {"password": "short1"},          # too short
        {"password": "12345678"},        # no letter
        {"password": "abcdefgh"},        # no number
        {"name": "A"},                   # too short
        {"name": "   "},                 # whitespace only
        {"name": "x" * 51},
        {"password": "a1" * 70},         # > 128 chars
    ):
        r = register(client, **over)
        assert r.status_code == 422, over
        assert r.json()["code"] == "VALIDATION_ERROR"


def test_register_wrong_types_and_injection_shapes(client):
    for over in ({"email": {"$gt": ""}}, {"password": 12345678}, {"name": ["a"]}, {"email": None}):
        assert register(client, **over).status_code == 422


def test_register_malformed_json(client):
    r = client.post(
        "/api/auth/register", content="{bad json", headers={"Content-Type": "application/json"}
    )
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"


def test_role_cannot_be_set_by_client(client):
    r = register(client, role="admin")
    assert r.status_code == 201 and r.json()["data"]["user"]["role"] == "user"


# ---------- Login ----------
def test_login_success(client):
    register(client)
    r = login(client)
    assert r.status_code == 200 and r.json()["data"]["token"]


def test_login_email_case_insensitive(client):
    register(client)
    assert login(client, email="M@X.com").status_code == 200


def test_login_wrong_password_and_unknown_email_identical(client):
    register(client)
    a = login(client, password="Wrong1234")
    b = login(client, email="nobody@x.com")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()
    assert a.json()["code"] == "INVALID_CREDENTIALS"


def test_login_missing_or_bad_input(client):
    assert client.post("/api/auth/login", json={}).status_code == 422
    assert login(client, password="").status_code == 422
    assert client.post("/api/auth/login", json={"email": {"$ne": ""}, "password": "x"}).status_code == 422


# ---------- Protected routes ----------
def test_me_without_token(client):
    r = client.get("/api/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "NO_TOKEN"


def test_me_with_garbage_token(client):
    r = client.get("/api/auth/me", headers=auth("garbage"))
    assert r.status_code == 401 and r.json()["code"] == "TOKEN_INVALID"


def test_me_with_valid_token(client):
    token = register(client).json()["data"]["token"]
    r = client.get("/api/auth/me", headers=auth(token))
    assert r.status_code == 200 and r.json()["data"]["user"]["email"] == "m@x.com"


def test_expired_token(client):
    uid = register(client).json()["data"]["user"]["id"]
    expired = jwt.encode({"sub": uid, "tv": 0, "exp": 1}, "x" * 64, algorithm="HS256")
    r = client.get("/api/auth/me", headers=auth(expired))
    assert r.status_code == 401 and r.json()["code"] == "TOKEN_EXPIRED"


def test_token_signed_with_wrong_secret(client):
    uid = register(client).json()["data"]["user"]["id"]
    forged = jwt.encode({"sub": uid, "tv": 0, "exp": 9999999999}, "y" * 64, algorithm="HS256")
    assert client.get("/api/auth/me", headers=auth(forged)).json()["code"] == "TOKEN_INVALID"


def test_alg_none_token_rejected(client):
    uid = register(client).json()["data"]["user"]["id"]
    none_tok = jwt.encode({"sub": uid, "tv": 0, "exp": 9999999999}, None, algorithm="none")
    assert client.get("/api/auth/me", headers=auth(none_tok)).status_code == 401


def test_token_missing_claims_rejected(client):
    forged = jwt.encode({"sub": "abc"}, "x" * 64, algorithm="HS256")
    assert client.get("/api/auth/me", headers=auth(forged)).status_code == 401


def test_non_bearer_scheme_rejected(client):
    token = register(client).json()["data"]["token"]
    r = client.get("/api/auth/me", headers={"Authorization": f"Basic {token}"})
    assert r.status_code == 401


# ---------- Logout ----------
def test_logout_revokes_token(client):
    token = register(client).json()["data"]["token"]
    assert client.post("/api/auth/logout", headers=auth(token)).status_code == 200
    r = client.get("/api/auth/me", headers=auth(token))
    assert r.status_code == 401 and r.json()["code"] == "SESSION_REVOKED"


def test_logout_requires_auth(client):
    assert client.post("/api/auth/logout").status_code == 401


def test_can_login_again_after_logout(client):
    old = register(client).json()["data"]["token"]
    client.post("/api/auth/logout", headers=auth(old))
    new = login(client).json()["data"]["token"]
    assert client.get("/api/auth/me", headers=auth(new)).status_code == 200
    assert client.get("/api/auth/me", headers=auth(old)).status_code == 401


# ---------- Misc ----------
def test_unknown_route_json_404(client):
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"


def test_rate_limit(client):
    limiter.enabled = True
    limiter.reset()
    try:
        codes = [login(client).status_code for _ in range(12)]
        assert 429 in codes
    finally:
        limiter.enabled = False
        limiter.reset()


def test_health(client):
    assert client.get("/api/health").json()["success"] is True
