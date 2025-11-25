"""Worker tasks for job queue processing."""

import logging
from typing import Dict, Any, Optional
from rq import get_current_job

logger = logging.getLogger(__name__)


def generate_summary_task(ticket_number: int) -> Dict[str, Any]:
    """
    Worker task to generate clinical summary.
    
    Args:
        ticket_number: Ticket number
        
    Returns:
        Summary result
    """
    from backend.core.orchestrator import get_orchestrator
    from backend.core.job_queue import update_job_progress
    
    job = get_current_job()
    
    try:
        logger.info(f"[Job {job.id}] Starting summary generation for ticket {ticket_number}")
        
        update_job_progress(job, 10, "🔍 Fetching patient data...")
        
        orchestrator = get_orchestrator()
        
        update_job_progress(job, 50, "🧠 Analyzing assessments...")
        
        summary = orchestrator.generate_summary(ticket_number)
        
        update_job_progress(job, 100, "✅ Summary generated successfully")
        
        result = {
            "ticket_number": ticket_number,
            "summary": summary,
            "status": "success"
        }
        
        logger.info(f"[Job {job.id}] Summary generation completed for ticket {ticket_number}")
        return result
        
    except Exception as e:
        logger.exception(f"[Job {job.id}] Error generating summary for ticket {ticket_number}")
        raise


def generate_historical_task(user_id: str, force_regenerate: bool, latest_summary: Optional[str] = None) -> Dict[str, Any]:
    """
    Worker task to generate historical analysis.
    
    Args:
        user_id: User ID
        latest_summary: Optional latest summary (if None, will generate it)
        
    Returns:
        Historical analysis result
    """
    from backend.core.services.user_service import get_user_service
    from backend.core.services.historical_analysis import get_historical_analysis_service
    from backend.core.orchestrator import get_orchestrator
    from backend.core.job_queue import update_job_progress
    
    job = get_current_job()
    
    try:
        logger.info(f"[Job {job.id}] Starting historical analysis for user {user_id}")
        
        update_job_progress(job, 5, "📋 Fetching user tickets...")
        
        # Get user tickets
        user_service = get_user_service()
        tickets = user_service.get_user_tickets(user_id)
        
        if not tickets:
            return {
                "user_id": user_id,
                "overall_analysis": "No tickets found for this user.",
                "assessment_analyses": [],
                "status": "success"
            }
        
        latest_ticket = tickets[0]['ticket_number']
        
        # Generate latest summary if not provided
        if not latest_summary:
            update_job_progress(job, 10, "📝 Generating latest summary...")
            orchestrator = get_orchestrator()
            latest_summary = orchestrator.generate_summary(latest_ticket, user_id, force_generate=force_regenerate)
        
        # Generate historical analysis
        if len(tickets) > 1:
            update_job_progress(job, 20, "📊 Analyzing historical trends...")
            
            analysis_service = get_historical_analysis_service()
            result = analysis_service.analyze_historical_trends(
                member_id=user_id,
                tickets=tickets,
                latest_summary=latest_summary,
                force_regenerate=force_regenerate
            )
            
            update_job_progress(job, 100, "✅ Historical analysis complete")
        else:
            # Single ticket - no historical data
            result = {
                "overall_analysis": "This is the user's first assessment. No historical data available for comparison.",
                "assessment_analyses": []
            }
            update_job_progress(job, 100, "ℹ️ First assessment - no history")
        
        result["user_id"] = user_id
        result["latest_ticket"] = latest_ticket
        result["total_tickets"] = len(tickets)
        result["status"] = "success"
        
        logger.info(f"[Job {job.id}] Historical analysis completed for user {user_id}")
        return result
        
    except Exception as e:
        logger.exception(f"[Job {job.id}] Error generating historical analysis for user {user_id}")
        raise
