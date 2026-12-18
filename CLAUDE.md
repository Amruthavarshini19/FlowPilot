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
