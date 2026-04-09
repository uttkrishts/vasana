"""Job-based async endpoints (Redis Queue)."""

import logging

from fastapi import APIRouter, HTTPException

from backend.api.schema.job import JobResponse, JobStatusResponse
from backend.api.schema.summary import UserSummaryRequest

logger = logging.getLogger(__name__)

router = APIRouter(tags=["jobs"])


@router.post("/users/summary/generate-async", response_model=JobResponse)
async def generate_user_summary_async(request: UserSummaryRequest) -> JobResponse:
    """
    Submit a user summary generation job to the queue.
    Args:
        request: Request with user_id
    Returns:
        Job ID for polling status
    """
    try:
        from backend.core.job_queue import enqueue_summary_job

        logger.info(f"Submitting summary generation job for user {request.user_id}")
        job_id = enqueue_summary_job(
            request.user_id,
            request.force_regenerate,
            request.for_member,
            request.event_id,
        )

        return JobResponse(
            job_id=job_id,
            status="queued",
            message=f"Summary generation job submitted for user {request.user_id}",
        )
    except Exception as e:
        logger.exception(f"Error submitting summary job for user {request.user_id}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/users/historical/generate-async", response_model=JobResponse)
async def generate_historical_async(request: UserSummaryRequest) -> JobResponse:
    """
    Submit a historical analysis job to the queue.
    Args:
        request: Request with user_id
    Returns:
        Job ID for polling status
    """
    try:
        from backend.core.job_queue import enqueue_historical_job

        logger.info(f"Submitting historical analysis job for user {request.user_id}")
        job_id = enqueue_historical_job(request.user_id, request.force_regenerate)

        return JobResponse(
            job_id=job_id,
            status="queued",
            message=f"Historical analysis job submitted for user {request.user_id}",
        )
    except Exception as e:
        logger.exception(f"Error submitting historical job for user {request.user_id}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/jobs/{job_id}/status", response_model=JobStatusResponse)
async def get_job_status_endpoint(job_id: str) -> JobStatusResponse:
    """
    Get status of a job by ID (polling endpoint).
    Args:
        job_id: Job ID
    Returns:
        Job status with progress, result, or error
    """
    try:
        from backend.core.job_queue import get_job_status

        status = get_job_status(job_id)
        result = status.get("result")
        return JobStatusResponse(
            job_id=status.get("job_id", job_id),
            status=status.get("status", "unknown"),
            message=status.get("message", ""),
            progress=status.get("progress", 0),
            created_at=status.get("created_at"),
            started_at=status.get("started_at"),
            ended_at=status.get("ended_at"),
            result=result.model_dump() if hasattr(result, "model_dump") else result,
            error=status.get("error"),
        )
    except Exception as e:
        logger.exception(f"Error getting status for job {job_id}")
        raise HTTPException(status_code=500, detail=str(e))
