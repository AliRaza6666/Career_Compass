# Career Compass: Authentication API

Base URL (local): `http://localhost:8000` · Interactive docs: `http://localhost:8000/docs`
Auth: **JWT bearer token**. Every endpoint below is JSON in, JSON out.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/auth/register` | none | Create an account (also logs the user in) |
| POST | `/api/auth/login` | none | Log in with email + password |
| GET | `/api/auth/me` | **token** | Who am I? (use it to restore a session on page load) |
| POST | `/api/auth/logout` | **token** | End the session on the server |
| GET | `/api/health` | none | Is the API up? |

## Conventions
- Success: `{"success": true, "message": "...", "data": {...}}`
- Error: `{"success": false, "code": "SOME_CODE", "message": "human text", "errors": [...]}` (`errors` only for validation).
  **Branch on `code`, never on `message`** (messages may be reworded; codes are stable).
- Send the token as `Authorization: Bearer <token>` (the word `Bearer`, a space, then the token).
- Emails are trimmed and lower-cased by the server: `Sara@X.com` and `sara@x.com` are the same account.

## Input rules
| Field | Rule |
|---|---|
| `name` | 2-50 characters after trimming. No control characters (newline, tab, NUL). Urdu, accents and emoji are fine. |
| `email` | Valid address, max 254 characters. |
| `password` | 8-128 characters, at least one letter **and** one number. Spaces are allowed and kept. |

## POST /api/auth/register
Request
```json
{ "name": "Sara Khan", "email": "sara@example.com", "password": "Pass1234" }
```
**201 Created**
```json
{
  "success": true,
  "message": "Registration successful",
  "data": {
    "user": {
      "id": "65cddae8-e96b-407a-a549-7f92760a40d1",
      "name": "Sara Khan",
      "email": "sara@example.com",
      "role": "user",
      "created_at": "2026-12-12T02:15:25.432972Z"
    },
    "token": "eyJhbGciOiJIUzI1NiIs...",
    "token_type": "bearer"
  }
}
```
Errors: **409** `EMAIL_TAKEN` · **422** `VALIDATION_ERROR` · **429** `RATE_LIMITED` · **503** `SERVICE_UNAVAILABLE`

Duplicate (409):
```json
{ "success": false, "code": "EMAIL_TAKEN", "message": "An account with this email already exists" }
```
Invalid input (422): one entry per bad field, so the form can show each message next to its input.
```json
{
  "success": false,
  "code": "VALIDATION_ERROR",
  "message": "Invalid or missing input",
  "errors": [
    { "field": "name", "message": "String should have at least 2 characters" },
    { "field": "email", "message": "value is not a valid email address: An email address must have an @-sign." },
    { "field": "password", "message": "String should have at least 8 characters" }
  ]
}
```
A `role` field in the request is ignored. Everyone registers as `"user"`.

## POST /api/auth/login
Request
```json
{ "email": "sara@example.com", "password": "Pass1234" }
```
**200 OK**: same shape as register (`message`: `"Login successful"`).
Errors: **401** `INVALID_CREDENTIALS` · **422** `VALIDATION_ERROR` · **429** `RATE_LIMITED` · **503** `SERVICE_UNAVAILABLE`
```json
{ "success": false, "code": "INVALID_CREDENTIALS", "message": "Invalid email or password" }
```
A wrong password and an unknown email return the **identical** response on purpose (so nobody can discover which emails have accounts). Do not try to tell them apart in the UI.

## GET /api/auth/me
Header: `Authorization: Bearer <token>`
**200 OK**
```json
{ "success": true, "data": { "user": { "id": "...", "name": "Sara Khan", "email": "sara@example.com", "role": "user", "created_at": "..." } } }
```

## POST /api/auth/logout
Header: `Authorization: Bearer <token>` · No body.
**200 OK**
```json
{ "success": true, "message": "Logged out successfully" }
```
The token (and every other token issued to that user) stops working **immediately**. Logging out on one device logs out all devices.

## Error code reference
| HTTP | `code` | Meaning | What the frontend should do |
|---|---|---|---|
| 401 | `NO_TOKEN` | No `Authorization: Bearer` header | Send user to login |
| 401 | `TOKEN_INVALID` | Garbage, tampered, or incomplete token | Clear token, send to login |
| 401 | `TOKEN_EXPIRED` | Token older than its lifetime (24 h) | Clear token, send to login |
| 401 | `SESSION_REVOKED` | User logged out (any device) or account removed | Clear token, send to login |
| 401 | `INVALID_CREDENTIALS` | Wrong email or password | Show "Invalid email or password". **Do not** clear anything |
| 403 | `FORBIDDEN` | Logged in but wrong role | Show "no permission" |
| 404 | `NOT_FOUND` | Unknown route | Developer bug |
| 405 | `HTTP_ERROR` | Wrong HTTP method | Developer bug |
| 409 | `EMAIL_TAKEN` | Email already registered | Offer "log in instead" |
| 422 | `VALIDATION_ERROR` | Bad or missing input | Show `errors[].message` under `errors[].field` |
| 429 | `RATE_LIMITED` | Too many attempts (10/min per IP on register and login) | Wait `Retry-After` seconds (60) |
| 503 | `SERVICE_UNAVAILABLE` | Database busy or down | Retry after `Retry-After` seconds (5) |
| 500 | `SERVER_ERROR` | Unexpected bug (details only in server log) | Generic "something went wrong" |

All 401 responses include the header `WWW-Authenticate: Bearer`.

## The token
- JWT, HS256. Claims: `sub` (user id), `tv` (session version), `iat`, `exp`. **Lifetime: 24 hours** (`JWT_EXPIRE_MINUTES`).
- Treat it as an opaque string. Never decode it in the frontend to make decisions; call `/api/auth/me` instead.
- There is no refresh token yet. When it expires the user logs in again.

## Frontend integration
**Logout and clearing the session.** The server keeps no cookie, so "clearing the session" means the frontend deleting its stored token.
`logout()` below calls the API (so a stolen copy of the token dies) and then **always** deletes the local token, even if the request failed.
The client also clears the token automatically on `NO_TOKEN`, `TOKEN_INVALID`, `TOKEN_EXPIRED` and `SESSION_REVOKED`.

**On app start:** if a token is stored, call `GET /api/auth/me`. 200 = restore the user, 401 = show the login page.

**CORS:** the browser may only call the API from the origins listed in `CLIENT_URL` (backend `.env`).
`localhost` and `127.0.0.1` are different origins. Tell the backend owner your exact dev URL and port. A server crash (500) also appears in the browser as a CORS error, so check the backend terminal first.

**Storage tradeoff:** the example keeps the token in `localStorage`, which is simple but readable by any script on the page. Never render untrusted HTML, and never log the token.

Tested reference client (`docs/frontend_example.js`, runs in browsers and Node 18+):
```js
// Minimal frontend client for the Career Compass auth API (works in any browser, and in Node 18+).
// The token is stored in localStorage here for simplicity. Any JavaScript on your page can read it,
// so never render untrusted HTML (XSS) and never log the token.

const API = "http://localhost:8000";
const TOKEN_KEY = "cc_token";
const SESSION_ENDING_CODES = ["NO_TOKEN", "TOKEN_EXPIRED", "TOKEN_INVALID", "SESSION_REVOKED"];

function getToken() { return localStorage.getItem(TOKEN_KEY); }
function clearSession() { localStorage.removeItem(TOKEN_KEY); /* + reset your user state, redirect to /login */ }

async function api(path, { method = "GET", body, auth = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth && getToken()) headers.Authorization = `Bearer ${getToken()}`;
  const res = await fetch(API + path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  const data = await res.json();
  // Only these codes mean "your session is over". INVALID_CREDENTIALS (wrong password) must NOT clear anything.
  if (res.status === 401 && SESSION_ENDING_CODES.includes(data.code)) clearSession();
  return { ok: res.ok, status: res.status, data, retryAfter: res.headers.get("Retry-After") };
}

async function register(name, email, password) {
  const r = await api("/api/auth/register", { method: "POST", body: { name, email, password }, auth: false });
  if (r.ok) localStorage.setItem(TOKEN_KEY, r.data.data.token);   // registration also logs the user in
  return r;                                                         // else r.data.code / r.data.errors[] explain why
}

async function login(email, password) {
  const r = await api("/api/auth/login", { method: "POST", body: { email, password }, auth: false });
  if (r.ok) localStorage.setItem(TOKEN_KEY, r.data.data.token);
  return r;
}

async function currentUser() { return api("/api/auth/me"); }   // call on app start to restore a session

async function logout() {
  await api("/api/auth/logout", { method: "POST" });   // revokes the token on the server
  clearSession();                                       // ALWAYS clear locally, even if the request failed
}

if (typeof module !== "undefined") module.exports = { register, login, currentUser, logout, getToken, api };
```

## Protecting a new route (for backend teammates)
Add one parameter. The dependency verifies the token, checks it has not been revoked, and hands you the user.
```python
from fastapi import APIRouter, Depends
from app.auth.dependencies import get_current_user, require_role
from app.auth.models import User

router = APIRouter(prefix="/api/interviews", tags=["Interviews"])


@router.get("/mine")
def my_interviews(user: User = Depends(get_current_user)):
    return {"success": True, "data": {"owner_id": str(user.id), "items": []}}


@router.get("/all")
def all_interviews(user: User = Depends(require_role("admin"))):
    return {"success": True, "data": {"items": []}}
```
Then register it in `app/main.py` with `app.include_router(router)`. Roles can only be changed on the server (database), never through the API.
`tests/test_protecting_routes.py` runs exactly this pattern, so it is guaranteed to work as written.

## Known limitations
- Logout ends all sessions of that user, not just one device.
- No refresh token, password reset, or email verification yet.
- Registering reveals whether an email already has an account (`EMAIL_TAKEN`). This is a common trade-off without email verification.
- Rate limits are per server process and per IP address.
