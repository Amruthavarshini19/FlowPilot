# FlowPilot

Build "if this happens, then do that" automations on a drag-and-drop canvas. FlowPilot runs them in the
background, retries failures, shows every step live, and uses AI to build chains from a sentence and explain
why a run failed. Built for Indian small businesses, teams and developers.

## Project layout

```
frontend/   React + TypeScript + Vite + Tailwind (the website)
backend/    FastAPI + SQLAlchemy + Alembic + Celery (the API, workflow engine and workers)
docker/     Container support files
docker-compose.yml   The whole development stack
```

## Run it (Windows, macOS or Linux)

You need **Docker Desktop**. Nothing else has to be installed.

```bash
cp .env.example .env          # Windows PowerShell: copy .env.example .env
docker compose up --build
```

First start takes a few minutes. Then open:

| What | Where |
| --- | --- |
| Web app | http://localhost:5173 |
| API docs (try endpoints in the browser) | http://localhost:8000/api/v1/docs |
| Test inbox (emails the app sends) | http://localhost:8025 |
| Health check | http://localhost:5173/api/v1/health |

Code changes reload automatically in both the web app and the API. Stop with `Ctrl+C`; `docker compose down -v`
also wipes the database.

## Try the sign-up flow

1. Open http://localhost:5173 and click **Start for free**.
2. The 6-digit verification code arrives in the test inbox at http://localhost:8025 (no real email is sent).
3. Finish onboarding; your workspace, team and settings are now real.
   Pages that still show placeholder numbers carry a **Sample data** label until the engine (Phase 2–3) feeds them.

## Try a workflow (Phase 2)

1. **Templates** → *Enquiry alert* → **Use this template** → **Publish**.
2. Copy the webhook URL from the trigger step and send it a real request, e.g. in PowerShell:
   ```powershell
   Invoke-RestMethod -Method Post -ContentType 'application/json' -Uri '<webhook URL>' `
     -Body '{"name":"Kavya","email":"you@gmail.com","phone":"98765 43210","message":"Urgent: 40 kurtas"}'
   ```
3. Watch it on **Runs**: every step, its input and output, retries and errors. Emails arrive for real.

Google Sheets: **Connections → Connect Google**, then use a Sheets template. Needs `GOOGLE_CLIENT_ID` and
`GOOGLE_CLIENT_SECRET` in `.env` (see `.env.example`).

## Tests

```bash
docker compose exec api pytest            # backend (uses the separate flowpilot_test database)
docker compose exec api ruff check .      # backend lint
docker compose exec web pnpm test         # frontend
docker compose exec web pnpm typecheck
```

GitHub Actions runs all of these on every push (`.github/workflows/ci.yml`).

## Database changes

```bash
docker compose exec api alembic revision --autogenerate -m "describe the change"
docker compose exec api alembic upgrade head
```

## Build phases

| Phase | Scope | Status |
| --- | --- | --- |
| 0 | Foundation: monorepo, Docker stack, FastAPI/Celery skeleton, frontend routing | Done |
| 1 | Accounts & workspaces: signup, email verification, login, onboarding | Done |
| 2 | Workflow engine, webhooks, schedules, retries, runs UI, Google Sheets | Done |
| 3 | Drag-and-drop canvas, live run view (server-sent events), launch templates for support, invoices, onboarding, events | Done |
| 4 | Teams & security: invites, roles, encrypted connections, audit log, alerts | Planned |
| 5 | AI: describe-to-build, AI classify step, "Why did this fail?" | Planned |
| 6 | Dashboard metrics, Google sign-in, deployment, load test | Planned |
