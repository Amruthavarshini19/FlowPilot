from fastapi import APIRouter

from app.api.v1 import (
    ai,
    approvals,
    audit,
    auth,
    billing,
    connections,
    health,
    hooks,
    live,
    me,
    notifications,
    runs,
    search,
    team,
    workflows,
    workspaces,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(me.router)
api_router.include_router(workspaces.router)
api_router.include_router(billing.router)
api_router.include_router(workflows.router)
api_router.include_router(runs.router)
api_router.include_router(hooks.router)
api_router.include_router(connections.router)
api_router.include_router(live.router)
api_router.include_router(team.router)
api_router.include_router(audit.router)
api_router.include_router(approvals.router)
api_router.include_router(ai.router)
api_router.include_router(search.router)
api_router.include_router(notifications.router)
