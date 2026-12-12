"""The exact pattern documented in docs/AUTH_API.md for protecting a new route.
If this test breaks, the documentation is lying to your teammates."""
import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user, require_role
from app.auth.models import User
from app.core.database import get_db
from app.core.errors import register_exception_handlers
from tests.test_auth import auth, login, register

# ---- this block is what the docs show teammates ----
router = APIRouter(prefix="/api/interviews", tags=["Interviews"])


@router.get("/mine")
def my_interviews(user: User = Depends(get_current_user)):
    return {"success": True, "data": {"owner_id": str(user.id), "items": []}}


@router.get("/all")
def all_interviews(user: User = Depends(require_role("admin"))):
    return {"success": True, "data": {"items": []}}
# -----------------------------------------------------


@pytest.fixture()
def feature_client(client):
    feature_app = FastAPI()
    register_exception_handlers(feature_app)  # same JSON error format as the auth module
    feature_app.dependency_overrides[get_db] = client.app.dependency_overrides[get_db]
    feature_app.include_router(router)
    return TestClient(feature_app, raise_server_exceptions=False)


def test_protected_route_requires_token(feature_client):
    r = feature_client.get("/api/interviews/mine")
    assert r.status_code == 401 and r.json()["code"] == "NO_TOKEN"


def test_protected_route_works_with_valid_token_and_knows_the_user(client, feature_client):
    reg = register(client).json()["data"]
    r = feature_client.get("/api/interviews/mine", headers=auth(reg["token"]))
    assert r.status_code == 200 and r.json()["data"]["owner_id"] == reg["user"]["id"]


def test_protected_route_rejects_revoked_token(client, feature_client):
    token = register(client).json()["data"]["token"]
    client.post("/api/auth/logout", headers=auth(token))
    assert feature_client.get("/api/interviews/mine", headers=auth(token)).status_code == 401


def test_admin_route_forbidden_for_normal_user_allowed_for_admin(client, feature_client):
    from sqlalchemy import update

    user_token = register(client).json()["data"]["token"]
    r = feature_client.get("/api/interviews/all", headers=auth(user_token))
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN"

    # Roles are only changed on the server/DB, never through the API:
    with client.session_factory() as db:
        db.execute(update(User).values(role="admin"))
        db.commit()
    admin_token = login(client).json()["data"]["token"]
    assert feature_client.get("/api/interviews/all", headers=auth(admin_token)).status_code == 200
