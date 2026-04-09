import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Path, Query

from backend.api.schema.drill_down import FullAnalysisResponse, GroupedDrillDownResponse
from backend.core.services.drill_down_service import (
    get_full_analysis,
    get_grouped_drill_down,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/drill-down", tags=["drill-down"])


@router.get("/grouped", response_model=GroupedDrillDownResponse)
def fetch_grouped_drill_down(
    anchor_text: str = Query(
        ...,
        description="The drillable term clicked by user (e.g., 'Blood Pressure')",
    ),
    member_id: str = Query(...),
    ticket_number: int = Query(...),
    summary_id: Optional[int] = Query(None),
    max_sources: int = Query(3, ge=1, le=10),
):
    """
    Fetch grouped drill-down analysis for a specific anchor text.
    Args:
        anchor_text: The clicked drillable term
        member_id: Member identifier
        ticket_number: Ticket number
        summary_id: Optional summary ID for filtering
        max_sources: Maximum sources to return (default: 3)
    Returns:
        GroupedDrillDownResponse: Grouped sections by source
    """
    logger.info(
        f"Fetching drill-down for anchor='{anchor_text}', member={member_id}, ticket={ticket_number}"
    )

    result = get_grouped_drill_down(
        anchor_text=anchor_text,
        member_id=member_id,
        ticket_number=ticket_number,
        summary_id=summary_id,
        max_sources=max_sources,
    )
    if not result:
        logger.warning(
            f"No drill-down data found for anchor='{anchor_text}', member={member_id}"
        )
        raise HTTPException(
            status_code=404, detail=f"No analyses found mentioning '{anchor_text}'"
        )

    logger.info(
        f"Returning {result.shown_sources} of {result.total_sources} sources for '{anchor_text}'"
    )

    return result


@router.get("/analysis/{analysis_id}", response_model=FullAnalysisResponse)
def fetch_full_analysis(
    analysis_id: int = Path(
        ...,
        description="Unique analysis identifier",
        ge=1,
    ),
):
    """
    Fetch complete analysis with all sections.
    Args:
        analysis_id: Unique identifier of the analysis
    Returns:
        FullAnalysisResponse: Complete analysis with all sections
    """
    logger.info(f"Fetching full analysis for analysis_id={analysis_id}")

    result = get_full_analysis(analysis_id)

    if not result:
        logger.warning(f"Analysis {analysis_id} not found")
        raise HTTPException(status_code=404, detail=f"Analysis {analysis_id} not found")

    logger.info(
        f"Returning full analysis {analysis_id} with {result.total_sections} sections"
    )

    return result
