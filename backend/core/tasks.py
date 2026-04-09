"""Worker tasks for job queue processing."""

import logging
import time

from langchain_community.callbacks.manager import get_openai_callback
from rq import get_current_job

from backend.api.schema import (
    DrillDownItem,
    HistoricalTaskResult,
    SummaryTaskResult,
    TokenUsage,
)
from backend.core.logging_setup import setup_logging

setup_logging()

logger = logging.getLogger(__name__)


def generate_summary_task(
    user_id: str, force_regenerate: bool, for_member: bool, event_id: str
) -> SummaryTaskResult:
    """
    Worker task to generate clinical summary.
    """
    from backend.core.job_queue import update_job_progress
    from backend.core.orchestrator import get_orchestrator
    from backend.core.services.drill_down_service import build_drill_downs
    from backend.core.services.user_service import get_user_service

    job = get_current_job()
    start_time = time.time()
    latest_ticket = "unknown"

    try:
        update_job_progress(job, 5, "📋 Fetching user tickets...")
        user_service = get_user_service()
        tickets = user_service.get_user_tickets(user_id, event_id)

        if not tickets:
            raise ValueError(f"No tickets found for user {user_id}")

        latest_ticket = tickets[0]["ticket_number"]

        orchestrator = get_orchestrator()
        update_job_progress(job, 15, "🧠 Generating summary...")
        with get_openai_callback() as cb:
            result = orchestrator.generate_summary(
                latest_ticket,
                member_id=user_id,
                force_generate=force_regenerate,
                for_member=for_member,
                event_id=event_id,
                token_callback=cb,
            )

        drill_downs = []
        if result.has_content:
            update_job_progress(job, 60, "🔍 Building drill-downs...")
            try:
                drill_down_objects = build_drill_downs(
                    result.summary, user_id, latest_ticket, summary_id=result.summary_id
                )
                # Convert to Pydantic models
                drill_downs = [
                    DrillDownItem(
                        category=getattr(d, "category", "Unknown"),
                        content=getattr(d, "content", ""),
                        confidence=getattr(d, "confidence", None),
                    )
                    for d in drill_down_objects
                ]
            except Exception as e:
                logger.warning(f"[Job {job.id}] Drill-down generation failed: {e}")
        else:
            logger.warning(
                f"[Job {job.id}] No summary content to build drill-downs for ticket {latest_ticket}"
            )

        token_usage = TokenUsage(
            input_tokens=getattr(cb, "prompt_tokens", 0),
            output_tokens=getattr(cb, "completion_tokens", 0),
            total_cost=getattr(cb, "total_cost", 0.0),
        )
        logger.info(f"[Job {job.id}] Summary token usage: {token_usage.model_dump()}")

        processing_time = round(time.time() - start_time, 2)

        update_job_progress(job, 100, "✅ Summary generated successfully")

        # STEP 6: Return structured result
        return SummaryTaskResult(
            user_id=user_id,
            latest_ticket=latest_ticket,
            total_tickets=len(tickets),
            summary=result.summary,
            drill_downs=drill_downs,
            historical_analysis="",
            status="success",
            cached=result.cached,
            processing_time=processing_time,
            generated_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
            token_usage=token_usage,
            summary_id=result.summary_id,
        )

    except Exception as e:
        logger.exception(
            f"[Job {job.id}] Error generating summary for ticket {latest_ticket}"
        )
        raise


def generate_historical_task(
    user_id: str,
    force_regenerate: bool,
) -> HistoricalTaskResult:
    """
    Worker task to generate historical analysis.
    Args:
        user_id: User ID
        force_regenerate: Whether to bypass cache/regenerate the analysisk
    Returns:
        HistoricalTaskResult with analysis data
    """
    from backend.core.job_queue import update_job_progress
    from backend.core.services.historical_analysis import (
        get_historical_analysis_service,
    )
    from backend.core.services.user_service import get_user_service

    job = get_current_job()
    start_time = time.time()
    latest_ticket = "unknown"

    try:
        logger.info(f"[Job {job.id}] Starting historical analysis for user {user_id}")

        update_job_progress(job, 5, "📋 Fetching user tickets...")

        # Get user tickets
        user_service = get_user_service()
        tickets = user_service.get_user_tickets(user_id)

        if not tickets:
            update_job_progress(job, 100, "ℹ️ No tickets found for this user")
            return HistoricalTaskResult(
                user_id=user_id,
                latest_ticket=latest_ticket,
                total_tickets=0,
                overall_analysis="No tickets found for this user.",
                assessment_analyses=[],
                cached=False,
                status="success",
                generated_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
                processing_time=round(time.time() - start_time, 2),
            )

        latest_ticket = tickets[0]["ticket_number"]

        if len(tickets) > 1:
            update_job_progress(job, 20, "📊 Analyzing historical trends...")

            # Generate historical analysis (token tracking handled inside the service)
            analysis_service = get_historical_analysis_service()
            result = analysis_service.analyze_historical_trends(
                member_id=user_id,
                tickets=tickets,
                force_regenerate=force_regenerate,
            )

            # Convert HistoricalAnalysisResponse to task result format
            return HistoricalTaskResult(
                user_id=user_id,
                latest_ticket=str(latest_ticket),
                total_tickets=len(tickets),
                overall_analysis=result.overall_analysis,
                assessment_analyses=result.assessment_analyses,
                cached=result.cached,
                status="success",
                generated_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
                processing_time=round(time.time() - start_time, 2),
            )

        else:
            # Single ticket - no historical data
            update_job_progress(job, 100, "ℹ️ First assessment - no history")
            return HistoricalTaskResult(
                user_id=user_id,
                latest_ticket=str(latest_ticket),
                total_tickets=len(tickets),
                overall_analysis="This is the user's first assessment. No historical data available for comparison.",
                assessment_analyses=[],
                cached=False,
                status="success",
                generated_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
                processing_time=round(time.time() - start_time, 2),
            )

    except Exception as e:
        logger.exception(
            f"[Job {job.id}] Error generating historical analysis for user {user_id}"
        )
        raise
