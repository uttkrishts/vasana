"""Chat interaction request/response schemas."""

from typing import Optional

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    """Single chat message in a conversation."""

    role: str = Field(..., description="Message role: 'user' or 'assistant'")
    content: str = Field(..., description="Message content")


class UserChatRequest(BaseModel):
    """Request model for user-based chat interaction."""

    user_id: str = Field(..., description="User/Patient ID")
    message: str = Field(..., min_length=1, description="User message/question")
    session_id: Optional[str] = Field(
        default=None, description="Optional session ID for conversation tracking"
    )


class UserChatResponse(BaseModel):
    """Response model for user chat interaction."""

    session_id: Optional[str] = Field(
        default=None, description="Session ID for conversation tracking"
    )
    response: str = Field(..., description="Assistant's response")
    processing_time_ms: int = Field(
        ..., ge=0, description="Processing time in milliseconds"
    )
    status: str = Field(default="success", description="Response status")
