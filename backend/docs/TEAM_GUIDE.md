# Team Guide: set up, test, review (Auth module)

## 1. PostgreSQL (once)
Easiest is Docker:
```bash
docker run --name cc-pg -e POSTGRES_PASSWORD=dev -p 5432:5432 -d postgres:16
docker exec -it cc-pg psql -U postgres -c "CREATE DATABASE careercompass ENCODING 'UTF8' TEMPLATE template0;"
docker exec -it cc-pg psql -U postgres -c "CREATE DATABASE careercompass_test ENCODING 'UTF8' TEMPLATE template0;"
```
Native install: run the same two `CREATE DATABASE` lines in `psql`.
**The databases must be UTF8.** On an SQL_ASCII database the driver returns bytes and the app crashes on startup.
Check: `\l` in psql, column "Encoding".

## 2. Run the app
```bash
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                   # Windows: copy .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"   # paste into JWT_SECRET in .env
alembic upgrade head          # create the tables (also after every git pull)
uvicorn app.main:app --reload
```
Open http://localhost:8000/api/health -> `{"success":true,"message":"OK"}`.
> **Already have a dev database from the old version** (tables created by the app, no migration history)?
> `alembic upgrade head` will fail with `relation "users" already exists`. Either drop and recreate the database
> (simplest, dev data is disposable) **or** run `alembic stamp head` once to tell Alembic the schema is already current,
> then `alembic check` should print `No new upgrade operations detected`.

If it says `JWT_SECRET must be at least 32 characters`, you did not replace the placeholder.
If it says `Database schema is at revision None ... Run: alembic upgrade head`, you skipped the migrate step.

## 3. Automated tests (run BOTH before every PR)
```bash
pytest                                                                   # SQLite, fast
TEST_DATABASE_URL=postgresql+psycopg://postgres:dev@localhost:5432/careercompass_test pytest   # real
```
PowerShell: `$env:TEST_DATABASE_URL="postgresql+psycopg://postgres:dev@localhost:5432/careercompass_test"; pytest`
Expected: all green. SQLite shows 4 skipped (concurrency / pool tests need Postgres).

## 4. Postman, step by step
1. Start the server (section 2).
2. Postman -> **Import** -> select both files in `docs/postman/`:
   `CareerCompass_Auth_v2.postman_collection.json` and `CareerCompass_Local.postman_environment.json`.
3. Top-right environment dropdown -> choose **Career Compass - Local**.
4. **Folder 1 "Happy path"**: right-click folder -> **Run folder** -> Run. (Or open each request and press Send in order 1 -> 8.)
   - Request 2 invents a random email and saves it plus the token automatically. You never copy a token by hand.
   - Every request has built-in tests. Green = pass. Look at the **Test Results** tab.
5. **Folder 2 "Attack / bad input"**: run it after folder 1 (it reuses the email from step 2). All tests should be green.
6. **Folder 3 "Rate limit"**: right-click folder -> **Run folder** -> set **Iterations = 12** -> Run.
   Attempts 1-9 return 401, then 429. Attempt 12 must be 429 with a `Retry-After: 60` header.
   Afterwards **wait 60 seconds**: your IP is locked out of login for a minute, and re-running folder 1 straight away will hit 429.
7. Command line alternative (same checks, no GUI): `npm i -g newman`, then
   `newman run docs/postman/CareerCompass_Auth_v2.postman_collection.json --folder "1. Happy path (run in order)" --folder "2. Attack / bad input (run after folder 1)"`

## 5. Swagger quick check
http://localhost:8000/docs -> register -> copy `data.token` -> green **Authorize** button -> paste the token
(just the token, without the word Bearer) -> try `/api/auth/me`.

## 6. CORS (the one thing Postman cannot test)
Browsers enforce CORS, Postman does not.
```bash
python -m http.server 5173 --directory docs      # in a second terminal
```
Open http://localhost:5173/cors_check.html and press the button. Expected: "CORS OK ... 401".
Gotcha: a server crash (500) also shows up in the browser as a CORS error. Look at the uvicorn terminal first.

## 7. Git: your own branch, nothing reaches main until the team approves
```bash
git checkout main && git pull origin main
git checkout -b feature/auth-module
git status                                   # .env, .venv, *.db must NOT be listed
git add backend .github
git diff --cached --name-only                # last look at what will be committed
git commit -m "feat(auth): register, login, logout, JWT session revocation + tests"
git push -u origin feature/auth-module
```
GitHub -> **Compare & pull request** -> add teammates under **Reviewers**. `main` only changes when the PR is merged.
Make approval mandatory: repo **Settings -> Branches -> Add rule** for `main` -> *Require a pull request before merging*, 1 approval.
If a secret was ever committed: rotating it is the fix; deleting the file later does not remove it from history.

## 8. Changing the database (every teammate, every time)
1. Edit the model in `app/.../models.py`.
2. `alembic revision --autogenerate -m "short description"` -> **open and read** the new file in `migrations/versions/` (autogenerate can miss renames: it sees drop + add, which loses data).
3. `alembic upgrade head`, then `pytest` (on PostgreSQL). `test_migrations` fails if you forgot step 2.
4. Commit the model **and** the migration file together.
5. After `git pull`, run `alembic upgrade head` again.

## 9. Reviewer checklist
- [ ] `pytest` green on SQLite **and** PostgreSQL (CI also runs Postgres)
- [ ] Postman folders 1-3 green
- [ ] Any model change comes with a migration file you actually read
- [ ] `git diff` contains no `.env`, tokens, passwords, `*.db`
- [ ] Fresh clone follows README without manual fixes
