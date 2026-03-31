"""Drill-down API endpoints."""

from fastapi import APIRouter, HTTPException, Query

from backend.api.schemas import FullAnalysisResponse, GroupedDrillDownResponse
from backend.core.services.drill_down_service import (
    get_full_analysis,
    get_grouped_drill_down,
)

router = APIRouter(tags=["drill-down"])


@router.get("/drill-down", response_model=GroupedDrillDownResponse)
def fetch_grouped_drill_down(
    anchor: str = Query(..., description="The term the user clicked on"),
    member_id: str = Query(...),
    ticket_number: int = Query(...),
    summary_id: int | None = Query(None),
    max_sources: int = Query(3, ge=1, le=10),
):
    """
    Fetch focused sections from all analyses that mention the clicked term.
    Called when user clicks a linked term in the summary.
    """
    result = get_grouped_drill_down(
        anchor_text=anchor,
        member_id=member_id,
        ticket_number=ticket_number,
        summary_id=summary_id,
        max_sources=max_sources,
    )
    if not result:
        raise HTTPException(
            status_code=404,
            detail=f"No analyses found mentioning '{anchor}'",
        )
    return result


@router.get("/drill-down/{analysis_id}/full", response_model=FullAnalysisResponse)
def fetch_full_analysis(analysis_id: int):
    """
    Fetch all sections of a single analysis.
    Called when user clicks "Show Full Analysis" on a source group.
    """
    result = get_full_analysis(analysis_id)
    if not result:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return result
