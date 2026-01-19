"""Job queue system using Redis and RQ for long-running tasks."""

import logging
import os
from typing import Any, Dict, Optional

from redis import Redis
from rq import Queue
from rq.job import Job

logger = logging.getLogger(__name__)

# Redis connection
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", None)

# Don't decode responses - RQ handles serialization internally
redis_conn = Redis(
    host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB, password=REDIS_PASSWORD
)

# Job queues
summary_queue = Queue("summary", connection=redis_conn)
historical_queue = Queue("historical", connection=redis_conn)


def enqueue_summary_job(
    user_id: str, force_regenerate: bool, for_member: bool, event_id: str
) -> str:
    """
    Enqueue a summary generation job.

    Args:
        user_id: User ID to analyze

    Returns:
        Job ID
    """
    from backend.core.workers import generate_summary_task

    job = summary_queue.enqueue(
        generate_summary_task,
        user_id,
        force_regenerate,
        for_member,
        event_id,
        job_timeout="1h",  # 1 hour timeout
        result_ttl=86400,  # Keep result for 24 hours
        failure_ttl=86400,  # Keep failure info for 24 hours
    )

    logger.info(f"Enqueued summary job {job.id} for for user {user_id}")
    return job.id


def enqueue_historical_job(
    user_id: str,
    force_regenerate: bool,
    event_id: str,
    latest_summary: Optional[str] = None,
) -> str:
    """
    Enqueue a historical analysis job.

    Args:
        user_id: User ID to analyze
        latest_summary: Optional latest summary to include

    Returns:
        Job ID
    """
    from backend.core.workers import generate_historical_task

    job = historical_queue.enqueue(
        generate_historical_task,
        user_id,
        force_regenerate,
        event_id,
        latest_summary,
        job_timeout="1h",  # 1 hour timeout
        result_ttl=86400,  # Keep result for 24 hours
        failure_ttl=86400,  # Keep failure info for 24 hours
    )

    logger.info(f"Enqueued historical analysis job {job.id} for user {user_id}")
    return job.id


def get_job_status(job_id: str) -> Dict[str, Any]:
    """
    Get status of a job.

    Args:
        job_id: Job ID

    Returns:
        Dict with job status information
    """
    try:
        job = Job.fetch(job_id, connection=redis_conn)

        status = {
            "job_id": job_id,
            "status": job.get_status(),  # queued, started, finished, failed, stopped, scheduled, canceled
            "created_at": job.created_at.isoformat() if job.created_at else None,
            "started_at": job.started_at.isoformat() if job.started_at else None,
            "ended_at": job.ended_at.isoformat() if job.ended_at else None,
        }

        # Add result if finished
        if job.is_finished:
            status["result"] = job.result
            status["message"] = "Job completed successfully"

        # Add error if failed
        elif job.is_failed:
            status["error"] = str(job.exc_info) if job.exc_info else "Unknown error"
            status["message"] = "Job failed"

        # Add progress for running jobs
        elif job.is_started:
            # Try to get progress from job meta
            progress = job.meta.get("progress", 0)
            message = job.meta.get("message", "Processing...")
            status["progress"] = progress
            status["message"] = message

        elif job.is_queued:
            status["message"] = "Job is queued"
            status["progress"] = 0

        else:
            status["message"] = f"Job status: {job.get_status()}"

        return status

    except Exception as e:
        logger.error(f"Error fetching job {job_id}: {e}")
        return {
            "job_id": job_id,
            "status": "not_found",
            "error": f"Job not found: {str(e)}",
            "message": "Job not found or expired",
        }


def update_job_progress(job: Job, progress: int, message: str):
    """
    Update job progress metadata.

    Args:
        job: RQ Job instance
        progress: Progress percentage (0-100)
        message: Progress message
    """
    job.meta["progress"] = progress
    job.meta["message"] = message
    job.save_meta()
    logger.debug(f"Job {job.id}: {progress}% - {message}")
