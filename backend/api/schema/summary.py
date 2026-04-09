"""Summary generation request/response schemas."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class TokenUsage(BaseModel):
    """Token usage statistics from LLM calls."""

    input_tokens: int = Field(default=0, ge=0, description="Number of input tokens")
    output_tokens: int = Field(default=0, ge=0, description="Number of output tokens")
    total_cost: float = Field(default=0.0, ge=0.0, description="Total cost in USD")


class SummaryResult(BaseModel):
    """Internal result from orchestrator summary generation."""

    summary: str = Field(default="", description="Generated summary text")
    cached: bool = Field(default=False, description="Whether result was from cache")
    summary_id: Optional[int] = Field(
        default=None, description="Database ID of stored summary"
    )

    @property
    def has_content(self) -> bool:
        """Check if result has actual summary content."""
        return bool(self.summary and self.summary.strip())


class AssessmentAnalysis(BaseModel):
    """Analysis for individual assessment type."""

    assessment_type: str = Field(
        ..., description="Type of assessment (e.g., 'vitals', 'labs')"
    )
    assessment_name: str = Field(..., description="Human-readable assessment name")
    analysis: str = Field(..., description="Analysis content")
    ticket_count: int = Field(..., ge=0, description="Number of tickets analyzed")


class HistoricalAnalysisResponse(BaseModel):
    """Historical health data analysis response."""

    overall_analysis: str = Field(
        ..., description="Integrated overall analysis across all assessments"
    )
    assessment_analyses: list[AssessmentAnalysis] = Field(
        default_factory=list, description="List of individual assessment analyses"
    )
    cached: bool = Field(
        default=False, description="Whether result was retrieved from cache"
    )


class HistoricalTaskResult(BaseModel):
    """Complete result from background historical analysis task."""

    user_id: str = Field(..., description="User identifier")
    latest_ticket: str = Field(..., description="Most recent ticket number")
    total_tickets: int = Field(..., ge=0, description="Total number of tickets")
    overall_analysis: str = Field(
        ..., description="Integrated overall analysis across all assessments"
    )
    assessment_analyses: list[AssessmentAnalysis] = Field(
        default_factory=list, description="Individual analyses for each assessment type"
    )
    cached: bool = Field(
        default=False, description="Whether result was retrieved from cache"
    )
    status: str = Field(..., description="Task status")
    generated_at: str = Field(..., description="Generation timestamp (ISO format)")
    processing_time: float = Field(
        ..., ge=0.0, description="Processing time in seconds"
    )

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        """Ensure status is valid."""
        allowed = {"success", "partial_success", "failed"}
        if v not in allowed:
            raise ValueError(f"Status must be one of {allowed}")
        return v

    @property
    def is_successful(self) -> bool:
        """Check if task completed successfully."""
        return self.status == "success"


class UserSummaryRequest(BaseModel):
    """Request model for user-based summary generation."""

    user_id: str = Field(..., description="User/Patient ID")
    force_regenerate: bool = Field(
        default=False, description="Force new generation, ignore cache"
    )
    for_member: bool = Field(
        default=False, description="Generate member-facing summary"
    )
    event_id: Optional[str] = Field(
        default=None, description="Event ID for event-based summaries"
    )


class UserSummaryResponse(BaseModel):
    """Response model for user-based summary generation."""

    user_id: str = Field(..., description="User/Patient ID")
    latest_ticket: int = Field(..., description="Most recent ticket number")
    total_tickets: int = Field(..., ge=0, description="Total number of tickets")
    summary: str = Field(..., description="Generated clinical summary")
    historical_analysis: str = Field(
        default="", description="Historical analysis across tickets"
    )
    assessment_analyses: list[AssessmentAnalysis] = Field(
        default_factory=list, description="Individual analyses for each assessment type"
    )
    status: str = Field(default="success", description="Response status")
    cached: bool = Field(default=False, description="Whether response was from cache")
    processing_time: Optional[float] = Field(
        default=None, description="Processing time in seconds"
    )
    generated_at: Optional[str] = Field(
        default=None, description="Generation timestamp"
    )
    summary_id: Optional[int] = Field(default=None, description="Database summary ID")

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        """Ensure status is valid."""
        allowed = {"success", "partial_success", "failed"}
        if v not in allowed:
            raise ValueError(f"Status must be one of {allowed}")
        return v


class SummaryTaskResult(BaseModel):
    """Complete result from background summary generation task."""

    user_id: str = Field(..., description="User identifier")
    latest_ticket: int = Field(..., description="Most recent ticket number")
    total_tickets: int = Field(..., ge=0, description="Total number of tickets")
    summary: str = Field(default="", description="Generated clinical summary")
    drill_downs: list = Field(default_factory=list, description="Drill-down analyses")
    historical_analysis: str = Field(
        default="", description="Historical analysis if available"
    )
    status: str = Field(..., description="Task status")
    cached: bool = Field(default=False, description="Whether summary was cached")
    processing_time: float = Field(
        ..., ge=0.0, description="Processing time in seconds"
    )
    generated_at: datetime = Field(
        default_factory=datetime.utcnow, description="Generation timestamp"
    )
    token_usage: TokenUsage = Field(
        default_factory=TokenUsage, description="LLM token usage"
    )
    summary_id: Optional[int] = Field(default=None, description="Database summary ID")

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        """Ensure status is valid."""
        allowed = {"success", "partial_success", "failed"}
        if v not in allowed:
            raise ValueError(f"Status must be one of {allowed}")
        return v

    @property
    def is_successful(self) -> bool:
        """Check if task completed successfully."""
        return self.status == "success"

    def model_dump(self, **kwargs) -> dict:
        """Override to handle datetime serialization."""
        data = super().model_dump(**kwargs)
        if isinstance(data.get("generated_at"), datetime):
            data["generated_at"] = data["generated_at"].isoformat()
        return data
