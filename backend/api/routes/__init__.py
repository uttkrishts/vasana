"""API routes module."""

from fastapi import APIRouter

from backend.api.routes.drill_down import router as drill_down_router
from backend.api.routes.health import router as health_router
from backend.api.routes.jobs import router as jobs_router
from backend.api.routes.users import router as users_router
from backend.api.routes.vector_store import router as vector_store_router

# Create main router that includes all sub-routers
router = APIRouter(prefix="/api/v1")

router.include_router(health_router)
router.include_router(users_router)
router.include_router(jobs_router)
router.include_router(vector_store_router)
router.include_router(drill_down_router)

__all__ = ["router"]
