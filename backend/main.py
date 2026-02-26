"""Main FastAPI application entry point."""

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.api import router
from backend.config.settings import settings
from backend.core.logging_setup import setup_logging

# Configure logging (shared with RQ workers)
setup_logging(debug=settings.server.debug)

logger = logging.getLogger(__name__)

# Create FastAPI app
app = FastAPI(
    title="Health Summary System",
    description="Intelligent health assessment summary generation with ticket-based data ingestion",
    version="1.0.0",
    debug=settings.server.debug,
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.server.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API routes
app.include_router(router)

# Mount frontend static files if they exist
frontend_path = Path(__file__).parent.parent / "frontend"
if frontend_path.exists():
    app.mount(
        "/", StaticFiles(directory=str(frontend_path), html=True), name="frontend"
    )
    logger.info(f"Mounted frontend from {frontend_path}")


@app.on_event("startup")
async def startup_event():
    """Run on application startup."""
    logger.info("🚀 Health Summary System starting up...")
    logger.info(f"Server: {settings.server.host}:{settings.server.port}")
    logger.info(f"Debug mode: {settings.server.debug}")
    logger.info(f"Database: {settings.database.host}")


@app.on_event("shutdown")
async def shutdown_event():
    """Run on application shutdown."""
    logger.info("👋 Health Summary System shutting down...")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=settings.server.host,
        port=settings.server.port,
        reload=settings.server.debug,
    )
