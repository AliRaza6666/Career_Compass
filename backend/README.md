# Career Compass - Backend (Auth module)

FastAPI + PostgreSQL. Auth lives in `app/auth/`; shared infrastructure in `app/core/`.

## Run locally
```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env        # Windows: copy .env.example .env   -> then edit DATABASE_URL and JWT_SECRET
alembic upgrade head        # creates/updates the tables. Run it again after every `git pull`
uvicorn app.main:app --reload                           # http://localhost:8000/docs
```
Generate a secret: `python -c "import secrets; print(secrets.token_hex(32))"`

## Tests
```bash
pytest                                       # fast, in-memory SQLite (concurrency tests are skipped)
TEST_DATABASE_URL=postgresql+psycopg://postgres:dev@localhost:5432/careercompass_test pytest   # REAL check
```
Windows PowerShell: `$env:TEST_DATABASE_URL="postgresql+psycopg://..."; pytest`
The Postgres database name **must end in `_test`** (the tests drop all tables; a guard enforces this).
Always run the PostgreSQL variant before opening a PR. See `docs/TEAM_GUIDE.md`.

## Database changes (Alembic)

> **Already have a dev database from the old version** (tables created by the app, no migration history)?
> `alembic upgrade head` will fail with `relation "users" already exists`. Either drop and recreate the database
> (simplest, dev data is disposable) **or** run `alembic stamp head` once to tell Alembic the schema is already current,
> then `alembic check` should print `No new upgrade operations detected`.

Tables are **only** created by migrations (never by the app). After editing a model:
```bash
alembic revision --autogenerate -m "add x to users"   # then READ the generated file in migrations/versions/
alembic upgrade head
pytest                                                 # test_migrations fails if models and migrations disagree
```
The app refuses to start on an out-of-date database and tells you to run `alembic upgrade head`.
Two teammates adding a migration from the same parent creates two heads (`alembic heads`): the second to merge must run `alembic merge heads`.

## Deploying / multiple workers
```bash
alembic upgrade head                                   # ONCE per deploy (release command), before the workers
uvicorn app.main:app --workers 4 --proxy-headers       # workers only serve requests; they never touch the schema
```
Per worker: password hashing is capped (`PASSWORD_HASH_CONCURRENCY`, ~64 MiB each) and the DB pool is bounded
(`DB_POOL_SIZE` + `DB_MAX_OVERFLOW`). Check the arithmetic in `.env.example` against your host RAM and Postgres `max_connections`.
If the DB is down or the pool is exhausted the API answers `503` + `Retry-After`, not 500.

## Layout
```
app/main.py            app, CORS, rate limiter, routers
app/core/              config, database session/pool, security (hash/JWT), error handling, migration check
migrations/            Alembic migrations (the only thing that creates tables)
app/auth/              models, schemas (validation), service (logic), dependencies (route guard), router
tests/                 test_auth (core), test_auth_hardening (edge cases), test_scaling (hash cap, pool, 503), test_migrations
docs/AUTH_API.md       API reference: endpoints, request/response examples, error codes, frontend + backend integration
docs/frontend_example.js  tested reference client for the frontend team
docs/TEAM_GUIDE.md     how to set up, test, use Postman, and the Git/PR workflow
docs/postman/          Postman collection + environment
docs/cors_check.html   browser CORS check
```

## Known decisions / limitations (deliberate, not bugs)
- Logout revokes **all** sessions of that user (`token_version` is per user, not per device).
- Single access token, no refresh token yet (24h default).
- No password reset / email verification yet (needs an email provider decision).
- Registration answers 409 for a taken email, which reveals that the email has an account.
- Rate limiter is in-memory and per process (with N workers the effective limit is N x 10/min per IP). Behind a proxy/host (Render etc.) run uvicorn with
  `--proxy-headers --forwarded-allow-ips="*"` (only if the proxy is trusted) or every user shares one IP.
  Several workers/servers need Redis storage.
