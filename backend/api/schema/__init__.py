"""Pydantic schemas for API routes and internal models."""

# Common schemas
from .base import ErrorResponse, StatusResponse

# Chat schemas
from .chat import ChatMessage, UserChatRequest, UserChatResponse

# Drill-down schemas
from .drill_down import (
    DrillDownItem,
    FullAnalysisResponse,
    GroupedDrillDownResponse,
    SectionResponse,
    SourceGroupResponse,
)

# Job schemas
from .job import JobResponse, JobStatusResponse

# Summary schemas
from .summary import (
    AssessmentAnalysis,
    HistoricalAnalysisResponse,
    HistoricalTaskResult,
    SummaryResult,
    SummaryTaskResult,
    TokenUsage,
    UserSummaryRequest,
    UserSummaryResponse,
)

# User schemas
from .user import ValidateUserRequest, ValidateUserResponse

__all__ = [
    # Summary
    "SummaryResult",
    "SummaryTaskResult",
    "TokenUsage",
    "UserSummaryRequest",
    "UserSummaryResponse",
    "AssessmentAnalysis",
    "HistoricalAnalysisResponse",
    "HistoricalTaskResult",
    # Chat
    "ChatMessage",
    "UserChatRequest",
    "UserChatResponse",
    # Job
    "JobResponse",
    "JobStatusResponse",
    # Drill-down
    "DrillDownItem",
    "SectionResponse",
    "SourceGroupResponse",
    "GroupedDrillDownResponse",
    "FullAnalysisResponse",
    # User
    "ValidateUserRequest",
    "ValidateUserResponse",
    # Common
    "StatusResponse",
    "ErrorResponse",
]
