"""Common/shared schemas used across modules."""

from typing import Any, Optional

from pydantic import BaseModel, Field


class StatusResponse(BaseModel):
    """Generic status response."""

    status: str = Field(..., description="Status indicator (success, error, etc.)")
    message: str = Field(..., description="Human-readable status message")


class ErrorResponse(BaseModel):
    """Generic error response."""

    error: str = Field(..., description="Error type/code")
    message: str = Field(..., description="Error message")
    details: Optional[dict[str, Any]] = Field(
        default=None, description="Additional error details"
    )
