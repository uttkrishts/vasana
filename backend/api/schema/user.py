"""User validation request/response schemas."""

from pydantic import BaseModel, Field


class ValidateUserRequest(BaseModel):
    """Request payload for validating a user against an event."""

    user_id: str = Field(..., description="User/member identifier")


class ValidateUserResponse(BaseModel):
    """Response model for event-based user validation."""

    user_id: str = Field(..., description="User/member identifier")
    is_valid: bool = Field(
        ..., description="Whether the user is valid for the given event"
    )
    message: str = Field(..., description="Validation status message")
