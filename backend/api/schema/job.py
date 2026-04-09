"""Job queue request/response schemas."""

from typing import Any, Optional

from pydantic import BaseModel, Field


class JobResponse(BaseModel):
    """Response model for job submission."""

    job_id: str = Field(..., description="Unique job identifier")
    status: str = Field(default="queued", description="Initial job status")
    message: str = Field(..., description="Human-readable status message")


class JobStatusResponse(BaseModel):
    """Response model for job status polling."""

    job_id: str = Field(..., description="Unique job identifier")
    status: str = Field(
        ..., description="Current job status (queued, started, finished, failed)"
    )
    message: str = Field(..., description="Current status message")
    progress: int = Field(
        default=0, ge=0, le=100, description="Progress percentage (0-100)"
    )
    created_at: Optional[str] = Field(
        default=None, description="Job creation timestamp"
    )
    started_at: Optional[str] = Field(default=None, description="Job start timestamp")
    ended_at: Optional[str] = Field(
        default=None, description="Job completion timestamp"
    )
    result: Optional[dict[str, Any]] = Field(
        default=None, description="Job result data (when finished)"
    )
    error: Optional[str] = Field(
        default=None, description="Error message (when failed)"
    )
