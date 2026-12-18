# FlowPilot – notes for coding agents

Monorepo: `frontend/` (React 19, Vite 8, Tailwind 4, React Router, TanStack Query) and `backend/`
(FastAPI, Pydantic v2, SQLAlchemy 2 sync sessions, Alembic, Celery on Redis, PostgreSQL 16).
Run everything with `docker compose up --build` (see README).

## Conventions

- API lives under `/api/v1`. Every error response is `{"error": {"code", "message", "details"}}` (see
  `backend/app/core/errors.py`); raise `AppError` subclasses instead of `HTTPException`.
- Database sessions are synchronous so the API and Celery workers share the same engine code.
- Every tenant-owned table carries `workspace_id`; queries must filter on it.
- Schema changes go through Alembic migrations, never `create_all`.
- Backend tests run against a real Postgres database (`flowpilot_test`) and Redis db 15; `tests/conftest.py`
  forces those so tests never touch dev data.
- Frontend calls the API through `src/lib/api.ts` (`/api` is proxied by Vite in dev). Screens map to URLs in
  `src/lib/screens.ts`.
- Styling: global CSS lives in `frontend/src/index.css` (design tokens as CSS variables, dark and light via
  `data-theme`). Put global element styles inside `@layer base` so Tailwind utilities still apply.
- Frontend strings: use double quotes for strings that contain apostrophes.

## Auth and tenancy (Phase 1)

- Login uses two httpOnly cookies: `fp_access` (15-minute JWT, path `/api`) and `fp_refresh` (rotating opaque token,
  path `/api/v1/auth`, only its hash is stored). Reusing an old refresh token revokes that login everywhere; a reuse
  within 30 s is treated as two tabs racing (`refresh_race`).
- Workspace routes take `workspace_id` in the path and use the `Viewer` / `Editor` / `Admin` dependencies from
  `app/api/deps.py`. Non-members get 404, never 403.
- Record meaningful changes with `app.services.audit.record(...)` in the same transaction.
- Emails go through the `email.send` Celery task; tests read `app.services.email.outbox`.
- Product spec: `FlowPilot_Detailed_User_Research.pdf` (use cases UC-01..UC-35, behaviour rules in section 5,
  entities in section 8). Use India formats (IST, DD MMM YYYY, lakh grouping, paise for money).
- Frontend: `useMe()` / `useWorkspace()` from `src/lib/session.tsx`; `Guard` in `App.tsx` routes users by account
  state. Mark any screen that still shows placeholder data with `<SampleBadge />`.

## Workflow engine (Phase 2)

- Blocks live in `backend/app/engine/nodes.py` (+ `sheets.py`). Each declares a Pydantic `Config`, UI `fields`,
  `handles`, `side_effect`, and `execute()`. Raise `retryable(...)`, `permanent(...)` or `unknown(...)` from
  `app/engine/errors.py`; never retry something that might have happened already (use `unknown`).
- `app/engine/executor.py` runs a run step by step, committing after each step. Side-effect steps commit a
  `dispatching` attempt before acting, so a crash becomes “Unknown outcome”, never a duplicate.
- Waits and retries are stored in the DB (`runs.next_wake_at`); `app/engine/sweeper.py` (Celery beat, every 5 s)
  wakes them, recovers lost runs, fires schedules (slot time is the idempotency key) and checks connections.
- Templates use Jinja (sandboxed; `obj.items` reads the field, not the method). India filters: `inr`, `inr_paise`,
  `lakh`, `date_ist`, `datetime_ist`, `phone_in`.
- Tests use real local HTTP servers (`tests/engine_helpers.py`: `fake_api`, `fake_google`) and a movable clock
  (`frozen`). Run the sweeper with `tick()`.
