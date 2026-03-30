"""Pydantic request/response models for all API routes."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

# ===== User-based models =====


class UserSummaryRequest(BaseModel):
    """Request model for user-based summary generation."""

    user_id: str = Field(description="User/Patient ID")
    force_regenerate: bool = False
    for_member: bool = False
    event_id: Optional[str] = Field(
        description="event ID for event-based summaries", default=None
    )


class AssessmentAnalysis(BaseModel):
    """Model for individual assessment type analysis."""

    assessment_type: str
    assessment_name: str
    analysis: str
    ticket_count: int


class UserSummaryResponse(BaseModel):
    """Response model for user-based summary generation."""

    user_id: str
    latest_ticket: int
    total_tickets: int
    summary: str
    historical_analysis: str
    assessment_analyses: List[AssessmentAnalysis] = Field(
        default_factory=list,
        description="Individual analyses for each assessment type across all tickets",
    )
    status: str = "success"
    cached: bool = Field(
        default=False, description="Whether the response was served from cache"
    )
    processing_time: Optional[float] = Field(
        default=None, description="Processing time in seconds"
    )
    generated_at: Optional[str] = Field(
        default=None, description="Timestamp when content was generated"
    )


class ChatMessage(BaseModel):
    """Single chat message."""

    role: str = Field(description="Message role: 'user' or 'assistant'")
    content: str = Field(description="Message content")


class UserChatRequest(BaseModel):
    """Request model for user-based chat interaction."""

    user_id: str = Field(description="User/Patient ID")
    message: str = Field(description="User message/question")
    session_id: Optional[str] = Field(
        default=None, description="Optional session ID for conversation tracking"
    )


class UserChatResponse(BaseModel):
    """Response model for user chat interaction."""

    session_id: Optional[str] = Field(
        default=None, description="Session ID for conversation tracking"
    )
    response: str = Field(description="Assistant's response")
    processing_time_ms: int = Field(description="Processing time in milliseconds")
    status: str = "success"


class ValidateUserRequest(BaseModel):
    """Request payload for validating a user against an event."""

    user_id: str = Field(description="User / member identifier")


class ValidateUserResponse(BaseModel):
    """Response model for event-based user validation."""

    user_id: str = Field(description="User / member identifier")
    is_valid: bool = Field(description="Whether the user is valid for the given event")
    message: str = Field(description="Validation status message")


# ===== Job-based models =====


class JobResponse(BaseModel):
    """Response model for job submission."""

    job_id: str
    status: str = "queued"
    message: str


class JobStatusResponse(BaseModel):
    """Response model for job status."""

    job_id: str
    status: str
    message: str
    progress: int = 0
    created_at: Optional[str] = None
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


# ===== Drill-down models =====


class SectionResponse(BaseModel):
    heading: str
    content: str
    level: int


class SourceGroupResponse(BaseModel):
    source_id: int
    source_name: str
    source_category: str
    assessment_type: str
    focused_sections: list[SectionResponse]
    total_sections: int
    shown_sections: int


class GroupedDrillDownResponse(BaseModel):
    anchor_text: str
    groups: list[SourceGroupResponse]
    total_sources: int
    shown_sources: int
    remaining_sources: int


class FullAnalysisResponse(BaseModel):
    source_id: int
    source_name: str
    source_category: str
    assessment_type: str
    sections: list[SectionResponse]
    total_sections: int
    created_at: str | None = None
