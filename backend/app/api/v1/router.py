from fastapi import APIRouter

from app.api.v1.endpoints import achievements, auth, dashboard, sessions, statistics, topics, users

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(topics.router)
api_router.include_router(sessions.router)
api_router.include_router(dashboard.router)
api_router.include_router(statistics.router)
api_router.include_router(achievements.router)
