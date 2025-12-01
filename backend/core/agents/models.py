"""Data models for agent communication."""

from typing import Any, List

from pydantic import BaseModel, Field


class AssessmentItem(BaseModel):
    """Assessment item for worker processing."""

    assessment_type: str = Field(
        description="Type: wellness, behavior, physical or labs"
    )
    assessment_name: str = Field(description="Specific assessment name")
    payload: Any = Field(description="Assessment data payload")


class WorkerBatchArgs(BaseModel):
    """Arguments for worker batch processing."""

    items: List[AssessmentItem] = Field(
        description="List of assessment items to process"
    )
