"""Drill-down analysis request/response schemas."""

from typing import Optional

from pydantic import BaseModel, Field


class DrillDownItem(BaseModel):
    """Individual drill-down analysis item (internal use)."""

    category: str = Field(..., description="Category of the drill-down")
    content: str = Field(..., description="Drill-down content")
    confidence: Optional[float] = Field(
        default=None, ge=0.0, le=1.0, description="Confidence score"
    )


class SectionResponse(BaseModel):
    """Individual section within a source document."""

    heading: str = Field(..., description="Section heading")
    content: str = Field(..., description="Section content")
    level: int = Field(..., ge=1, description="Heading level (1-6)")


class SourceGroupResponse(BaseModel):
    """Group of sections from a single source."""

    source_id: int = Field(..., description="Source document ID")
    source_name: str = Field(..., description="Source document name")
    source_category: str = Field(
        ..., description="Source category (e.g., 'clinical_note')"
    )
    assessment_type: str = Field(
        ..., description="Assessment type (e.g., 'vitals', 'labs')"
    )
    focused_sections: list[SectionResponse] = Field(
        ..., description="Relevant sections from this source"
    )
    total_sections: int = Field(..., ge=0, description="Total sections in source")
    shown_sections: int = Field(..., ge=0, description="Number of sections shown")


class GroupedDrillDownResponse(BaseModel):
    """Grouped drill-down response for an anchor text."""

    anchor_text: str = Field(..., description="The highlighted text being drilled into")
    groups: list[SourceGroupResponse] = Field(
        ..., description="Source groups containing relevant info"
    )
    total_sources: int = Field(..., ge=0, description="Total number of sources")
    shown_sources: int = Field(..., ge=0, description="Number of sources shown")
    remaining_sources: int = Field(..., ge=0, description="Number of sources not shown")


class FullAnalysisResponse(BaseModel):
    """Full analysis response for a specific source."""

    source_id: int = Field(..., description="Source document ID")
    source_name: str = Field(..., description="Source document name")
    source_category: str = Field(..., description="Source category")
    assessment_type: str = Field(..., description="Assessment type")
    sections: list[SectionResponse] = Field(..., description="All sections from source")
    total_sections: int = Field(..., ge=0, description="Total number of sections")
    created_at: Optional[str] = Field(
        default=None, description="Source creation timestamp"
    )
