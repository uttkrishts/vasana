"""Health check endpoint."""

from fastapi import APIRouter

router = APIRouter(tags=["health-summary"])


@router.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "health-summary-system"}
