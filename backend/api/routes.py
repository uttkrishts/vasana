"""API routes for the Health Summary System."""

import logging
from typing import Dict, Any, List, Optional
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse, Response
from pydantic import BaseModel, Field
from backend.core.orchestrator import get_orchestrator
from backend.core.chat import get_chat_agent
from backend.core.services import get_s3_service, get_user_service, get_historical_analysis_service
from backend.core.data import fetch_ticket_data

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["health-summary"])


class SummaryRequest(BaseModel):
    """Request model for summary generation."""
    ticket_number: int = Field(description="Patient ticket number")


class ChatMessage(BaseModel):
    """Single chat message."""
    role: str = Field(description="Message role: 'user' or 'assistant'")
    content: str = Field(description="Message content")


class ChatRequest(BaseModel):
    """Request model for chat interaction."""
    ticket_number: int = Field(description="Patient ticket number")
    message: str = Field(description="User message/question")
    context: str = Field(default="", description="Previous summary context")
    conversation_history: List[ChatMessage] = Field(default=[], description="Previous conversation messages")


class UserChatRequest(BaseModel):
    """Request model for user-based chat interaction."""
    user_id: str = Field(description="User/Patient ID")
    message: str = Field(description="User message/question")
    context: str = Field(default="", description="Previous summary context")
    conversation_history: List[ChatMessage] = Field(default=[], description="Previous conversation messages")


class SummaryResponse(BaseModel):
    """Response model for summary generation."""
    ticket_number: int
    summary: str
    status: str = "success"


@router.post("/summary/generate", response_model=SummaryResponse)
async def generate_summary(request: SummaryRequest) -> SummaryResponse:
    """
    Generate a comprehensive health summary for a ticket.
    
    Args:
        request: Summary request with ticket number
        
    Returns:
        Generated clinical summary
    """
    try:
        logger.info(f"Received summary request for ticket {request.ticket_number}")
        
        orchestrator = get_orchestrator()
        summary = orchestrator.generate_summary(request.ticket_number)
        
        return SummaryResponse(
            ticket_number=request.ticket_number,
            summary=summary,
            status="success"
        )
        
    except ValueError as e:
        logger.error(f"Validation error: {e}")
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.exception(f"Error generating summary for ticket {request.ticket_number}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/summary/stream")
async def generate_summary_stream(request: SummaryRequest):
    """
    Generate a health summary with streaming updates (POST version).
    
    Args:
        request: Summary request with ticket number
        
    Returns:
        Server-sent events stream
    """
    async def event_generator():
        try:
            import json
            orchestrator = get_orchestrator()
            async for update in orchestrator.generate_summary_stream(request.ticket_number):
                yield f"data: {json.dumps(update)}\n\n"
        except Exception as e:
            logger.exception(f"Error in streaming for ticket {request.ticket_number}")
            yield f"data: {{\"type\": \"error\", \"message\": \"{str(e)}\"}}\n\n"
    
    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/tickets/{ticket_number}/stream")
async def generate_summary_stream_get(ticket_number: int):
    """
    Generate a health summary with streaming updates (GET version for EventSource).
    
    Args:
        ticket_number: Patient ticket number
        
    Returns:
        Server-sent events stream with progress updates
    """
    async def event_generator():
        try:
            import json
            import asyncio
            
            # Send heartbeat every 30 seconds to keep connection alive
            last_message_time = asyncio.get_event_loop().time()
            
            async def send_heartbeat_if_needed():
                nonlocal last_message_time
                current_time = asyncio.get_event_loop().time()
                if current_time - last_message_time > 30:  # 30 seconds since last message
                    last_message_time = current_time
                    return f"data: {json.dumps({'type': 'heartbeat'})}\n\n"
                return None
            
            orchestrator = get_orchestrator()
            async for update in orchestrator.generate_summary_stream(ticket_number):
                last_message_time = asyncio.get_event_loop().time()
                # Convert update to JSON and send as SSE
                yield f"data: {json.dumps(update)}\n\n"
                
                # Send heartbeat if needed between updates
                heartbeat = await send_heartbeat_if_needed()
                if heartbeat:
                    yield heartbeat
        except Exception as e:
            logger.exception(f"Error in streaming for ticket {ticket_number}")
            error_data = {"type": "error", "message": str(e)}
            yield f"data: {json.dumps(error_data)}\n\n"
    
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"  # Disable buffering for nginx
        }
    )


@router.post("/chat")
async def chat_with_summary(request: ChatRequest) -> Dict[str, Any]:
    """
    Chat with the system about a generated summary.
    
    Args:
        request: Chat request with ticket number, message, and context
        
    Returns:
        Chat response with assistant's answer
    """
    try:
        logger.info(f"Processing chat request for ticket {request.ticket_number}")
        
        if not request.context:
            raise HTTPException(
                status_code=400, 
                detail="Context (summary) is required for chat functionality"
            )
        
        # Get chat agent
        chat_agent = get_chat_agent()
        
        # Convert conversation history to dict format
        history = [msg.model_dump() for msg in request.conversation_history] if request.conversation_history else []
        
        # Get response from chat agent with data retrieval capabilities
        response = chat_agent.chat(
            user_message=request.message,
            summary_context=request.context,
            ticket_number=request.ticket_number,
            conversation_history=history
        )
        
        return {
            "ticket_number": request.ticket_number,
            "response": response,
            "status": "success"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Error in chat for ticket {request.ticket_number}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/users/chat")
async def chat_with_user_summary(request: UserChatRequest) -> Dict[str, Any]:
    """
    Chat with the system about a user's health summary and historical analysis.
    
    Args:
        request: User chat request with user ID, message, and context
        
    Returns:
        Chat response with assistant's answer
    """
    try:
        logger.info(f"Processing user chat request for user {request.user_id}")
        
        if not request.context:
            raise HTTPException(
                status_code=400, 
                detail="Context (summary) is required for chat functionality"
            )
        
        # Get chat agent
        chat_agent = get_chat_agent()
        
        # Convert conversation history to dict format
        history = [msg.model_dump() for msg in request.conversation_history] if request.conversation_history else []
        
        # For user-based chat, we need to get the latest ticket number for data retrieval
        # Get user service to find the latest ticket
        user_service = get_user_service()
        tickets = user_service.get_user_tickets(request.user_id)
        
        if not tickets:
            raise HTTPException(
                status_code=404,
                detail=f"No tickets found for user {request.user_id}"
            )
        
        # Extract ticket numbers and use the latest one for data retrieval context
        # tickets is a list of dicts with 'ticket_number' and 'ticket_date' keys
        ticket_numbers = [ticket['ticket_number'] for ticket in tickets]
        latest_ticket = max(ticket_numbers)
        
        # Get response from chat agent with data retrieval capabilities
        response = chat_agent.chat(
            user_message=request.message,
            summary_context=request.context,
            ticket_number=latest_ticket,
            conversation_history=history
        )
        
        return {
            "user_id": request.user_id,
            "response": response,
            "status": "success"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Error in user chat for user {request.user_id}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "health-summary-system"}


@router.get("/tickets/{ticket_number}/validate")
async def validate_ticket(ticket_number: int):
    """
    Validate if a ticket exists and has all required data.
    
    Args:
        ticket_number: Ticket number to validate
        
    Returns:
        Validation result
    """
    try:
        from backend.core.data import DataIngestionPipeline
        
        pipeline = DataIngestionPipeline()
        is_valid = pipeline.validate_ticket_exists(ticket_number)
        
        return {
            "ticket_number": ticket_number,
            "is_valid": is_valid,
            "message": "Ticket is valid" if is_valid else "Ticket is missing required data"
        }
        
    except Exception as e:
        logger.exception(f"Error validating ticket {ticket_number}")
        raise HTTPException(status_code=500, detail=str(e))

# TODO Remove this api from BE as well as FE
@router.get("/tickets/{ticket_number}/lab-report")
async def download_lab_report(ticket_number: int):
    """
    Download the first lab report for a ticket from S3.
    
    Args:
        ticket_number: Ticket number to fetch lab report for
        
    Returns:
        Lab report file as binary response
    """
    try:
        logger.info(f"Fetching lab report for ticket {ticket_number}")
        
        # Fetch ticket data to get documents
        raw_data = fetch_ticket_data(ticket_number)
        documents = raw_data.get("documents", [])
        
        if not documents:
            logger.warning(f"No lab documents found for ticket {ticket_number}")
            raise HTTPException(
                status_code=404, 
                detail=f"No lab reports found for ticket {ticket_number}"
            )
        
        # Get the first lab document
        lab_doc = documents[0]
        logger.info(f"Found lab document: {lab_doc.get('document_name')}")
        
        # Extract S3 URL from document
        # Check multiple possible field names: path, url, s3_url, file_url, document_url
        s3_url = (lab_doc.get('path') or 
                  lab_doc.get('url') or 
                  lab_doc.get('s3_url') or 
                  lab_doc.get('file_url') or 
                  lab_doc.get('document_url'))
        
        if not s3_url:
            logger.error(f"No S3 URL/path found in document: {lab_doc}")
            raise HTTPException(
                status_code=404,
                detail="S3 URL/path not found in document metadata"
            )
        
        logger.info(f"Retrieving file from S3: {s3_url}")
        
        # Get S3 service and download file
        s3_service = get_s3_service()
        file_content = s3_service.get_file_from_url(s3_url)
        
        if not file_content:
            logger.error(f"Failed to retrieve file from S3: {s3_url}")
            raise HTTPException(
                status_code=500,
                detail="Failed to retrieve file from S3"
            )
        
        # Determine content type and filename
        document_name = lab_doc.get('document_name', 'lab_report')
        
        # Get file metadata to determine content type
        metadata = s3_service.get_file_metadata(s3_url)
        content_type = metadata.get('content_type', 'application/pdf') if metadata else 'application/pdf'
        
        # Clean filename for download
        filename = f"{document_name}.pdf" if not document_name.endswith('.pdf') else document_name
        
        logger.info(f"Successfully retrieved lab report: {filename} ({len(file_content)} bytes)")
        
        return Response(
            content=file_content,
            media_type=content_type,
            headers={
                'Content-Disposition': f'attachment; filename="{filename}"'
            }
        )
        
    except HTTPException:
        raise
    except ValueError as e:
        logger.error(f"Validation error: {e}")
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.exception(f"Error downloading lab report for ticket {ticket_number}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


# ===== User-based endpoints =====

class UserSummaryRequest(BaseModel):
    """Request model for user-based summary generation."""
    user_id: str = Field(description="User/Patient ID")
    force_regenerate: bool = False


class AssessmentAnalysis(BaseModel):
    """Model for individual assessment type analysis."""
    assessment_type: str
    assessment_name: str
    analysis: str
    ticket_count: int


class UserSummaryResponse(BaseModel):
    """Response model for user-based summary generation."""
    user_id: str
    latest_ticket: int
    total_tickets: int
    summary: str
    historical_analysis: str
    assessment_analyses: List[AssessmentAnalysis] = Field(default_factory=list, description="Individual analyses for each assessment type across all tickets")
    status: str = "success"
    cached: bool = Field(default=False, description="Whether the response was served from cache")
    processing_time: Optional[float] = Field(default=None, description="Processing time in seconds")
    generated_at: Optional[str] = Field(default=None, description="Timestamp when content was generated")


@router.get("/users/{user_id}/validate")
async def validate_user(user_id: str):
    """
    Validate if a user exists in the database.
    
    Args:
        user_id: User/Patient ID to validate
        
    Returns:
        Validation result with ticket count
    """
    try:
        user_service = get_user_service()
        is_valid = user_service.validate_user_exists(user_id)
        
        ticket_count = 0
        if is_valid:
            tickets = user_service.get_user_tickets(user_id)
            ticket_count = len(tickets)
        
        return {
            "user_id": user_id,
            "is_valid": is_valid,
            "ticket_count": ticket_count,
            "message": f"User found with {ticket_count} ticket(s)" if is_valid else "User not found"
        }
        
    except Exception as e:
        logger.exception(f"Error validating user {user_id}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/users/{user_id}/tickets")
async def get_user_tickets_list(user_id: str):
    """
    Get all tickets for a user.
    
    Args:
        user_id: User/Patient ID
        
    Returns:
        List of tickets with dates
    """
    try:
        user_service = get_user_service()
        tickets = user_service.get_user_tickets(user_id)
        
        return {
            "user_id": user_id,
            "total_tickets": len(tickets),
            "tickets": tickets,
            "status": "success"
        }
        
    except ValueError as e:
        logger.error(f"Validation error: {e}")
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.exception(f"Error fetching tickets for user {user_id}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/users/summary/generate", response_model=UserSummaryResponse)
async def generate_user_summary(request: UserSummaryRequest) -> UserSummaryResponse:
    """
    Generate a comprehensive health summary for a user's latest ticket.
    Historical analysis should be requested separately via /users/summary/historical endpoint.
    
    Args:
        request: User summary request with user ID
        
    Returns:
        Latest summary (without historical analysis)
    """
    try:
        logger.info(f"Received user summary request for user {request.user_id}")
        
        # Get user service
        user_service = get_user_service()
        
        # Get all tickets for the user
        tickets = user_service.get_user_tickets(request.user_id)
        
        if not tickets:
            raise HTTPException(
                status_code=404, 
                detail=f"No tickets found for user {request.user_id}"
            )
        
        # Get latest ticket number
        latest_ticket = tickets[0]['ticket_number']
        logger.info(f"Latest ticket for user {request.user_id}: {latest_ticket}")
        
        # Generate summary for latest ticket
        orchestrator = get_orchestrator()
        
        # Check if we have cached summary first (unless force regenerate)
        if not request.force_regenerate:
            # Try to get cached summary from database
            from backend.core.services.database_service import db_integration_service
            cached_summary = db_integration_service.summary_service.get_summary(request.user_id, latest_ticket)
            
            if cached_summary:
                logger.info(f"Returning cached summary for user {request.user_id}, ticket {latest_ticket}")
                return UserSummaryResponse(
                    user_id=request.user_id,
                    latest_ticket=latest_ticket,
                    total_tickets=len(tickets),
                    summary=cached_summary.summary_text,
                    historical_analysis="",  # Empty by default, use /historical endpoint to generate
                    status="success",
                    cached=True,
                    processing_time=cached_summary.processing_time_seconds,
                    generated_at=cached_summary.created_at.isoformat() if cached_summary.created_at else None
                )
        
        # Generate new summary
        import time
        start_time = time.time()
        latest_summary = orchestrator.generate_summary(latest_ticket, member_id=request.user_id, force_generate=request.force_regenerate)
        processing_time = time.time() - start_time
        
        return UserSummaryResponse(
            user_id=request.user_id,
            latest_ticket=latest_ticket,
            total_tickets=len(tickets),
            summary=latest_summary,
            historical_analysis="",  # Empty by default, use /historical endpoint to generate
            status="success",
            cached=False,
            processing_time=processing_time,
            generated_at=time.strftime('%Y-%m-%dT%H:%M:%S')
        )
        
    except HTTPException:
        raise
    except ValueError as e:
        logger.error(f"Validation error: {e}")
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.exception(f"Error generating user summary for {request.user_id}")
        
        # Provide more specific error messages for common issues
        error_msg = str(e).lower()
        if 'connection' in error_msg or 'nodename' in error_msg or 'network' in error_msg:
            raise HTTPException(
                status_code=503,
                detail="Unable to connect to OpenAI API. Please check your internet connection and try again."
            )
        elif 'timeout' in error_msg:
            raise HTTPException(
                status_code=500, 
                detail="An unexpected error occurred. Please try again later."
            )
        else:
            raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/users/{user_id}/historical/stream")
async def generate_historical_analysis_stream(user_id: str):
    """
    Generate historical health analysis with streaming updates (GET version for EventSource).
    Sends periodic heartbeats to keep the connection alive.
    """
    import json
    import asyncio
    import time
    from fastapi.responses import StreamingResponse

    async def event_generator():
        try:
            HEARTBEAT_INTERVAL = 30  # seconds
            last_message_time = time.monotonic()

            async def send_heartbeat_if_needed():
                nonlocal last_message_time
                now = time.monotonic()
                if now - last_message_time >= HEARTBEAT_INTERVAL:
                    last_message_time = now
                    yield f": heartbeat {now}\n\n"  # colon prefix makes it a comment (ignored by EventSource)
            
            # Get user service
            user_service = get_user_service()

            # Validate user and tickets
            try:
                tickets = user_service.get_user_tickets(user_id)
            except ValueError as e:
                yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
                return
            except Exception as e:
                yield f"data: {json.dumps({'type': 'error', 'message': f'Database error: {str(e)}'})}\n\n"
                return

            latest_ticket = tickets[0]['ticket_number']

            # Initial progress message
            yield f"data: {json.dumps({'type': 'progress', 'step': 0, 'total_steps': 5, 'message': 'Generating latest summary...', 'progress': 5})}\n\n"
            last_message_time = time.monotonic()

            orchestrator = get_orchestrator()
            latest_summary = orchestrator.generate_summary(latest_ticket)

            # Historical analysis streaming
            if len(tickets) > 1:
                analysis_service = get_historical_analysis_service()
                async for update in analysis_service.analyze_historical_trends_stream(
                    tickets=tickets,
                    latest_summary=latest_summary,
                    member_id=user_id
                ):
                    yield f"data: {json.dumps(update)}\n\n"
                    last_message_time = time.monotonic()

                    # Check if heartbeat is needed after each update
                    async for hb in send_heartbeat_if_needed():
                        yield hb

                    # Small sleep to yield control (helps prevent blocking)
                    await asyncio.sleep(0.1)
            else:
                # No historical data
                result = {
                    "overall_analysis": "This is the user's first assessment. No historical data available.",
                    "assessment_analyses": []
                }
                yield f"data: {json.dumps({'type': 'complete', 'message': 'First assessment - no history', 'progress': 100, 'result': result})}\n\n"

            # Final heartbeat to ensure clean closure
            yield ": end-of-stream\n\n"

        except asyncio.CancelledError:
            # Client disconnected
            logger.info(f"Client disconnected from historical stream (user_id={user_id})")
            return
        except Exception as e:
            logger.exception(f"Error in streaming historical analysis for user {user_id}")
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )

@router.post("/users/summary/historical", response_model=UserSummaryResponse)
async def generate_historical_analysis(request: UserSummaryRequest) -> UserSummaryResponse:
    """
    Generate historical health analysis for a user based on all their tickets.
    This should be called after the initial summary is generated.
    
    Args:
        request: User summary request with user ID
        
    Returns:
        User summary with historical analysis included
    """
    try:
        logger.info(f"Received historical analysis request for user {request.user_id}")
        
        # Get user service
        user_service = get_user_service()
        
        # Get all tickets for the user
        tickets = user_service.get_user_tickets(request.user_id)
        
        if not tickets:
            raise HTTPException(
                status_code=404, 
                detail=f"No tickets found for user {request.user_id}"
            )
        
        # Get latest ticket number
        latest_ticket = tickets[0]['ticket_number']
        logger.info(f"Latest ticket for user {request.user_id}: {latest_ticket}")
        
        # Check if we have cached analysis first (unless force regenerate)
        if not request.force_regenerate and len(tickets) > 1:
            from backend.core.services.database_service import db_integration_service
            cached_analysis = db_integration_service.historical_service.get_latest_analysis(request.user_id)
            
            if cached_analysis:
                # Check if ticket list matches
                tickets_analyzed = [t['ticket_number'] for t in tickets[:5]]
                if set(cached_analysis.tickets_analyzed) == set(tickets_analyzed):
                    logger.info(f"Returning cached historical analysis for user {request.user_id}")
                    
                    # Get cached summary too
                    cached_summary = db_integration_service.summary_service.get_summary(request.user_id, latest_ticket)
                    summary_text = cached_summary.summary_text if cached_summary else ""
                    
                    # Get assessment analyses
                    _, assessment_analyses_db = db_integration_service.historical_service.get_analysis_with_assessments(cached_analysis.id)
                    assessment_analyses = [
                        AssessmentAnalysis(
                            assessment_type=aa.assessment_type,
                            assessment_name=aa.assessment_name,
                            analysis=aa.analysis_text,
                            ticket_count=aa.ticket_count
                        ) for aa in assessment_analyses_db
                    ]
                    
                    return UserSummaryResponse(
                        user_id=request.user_id,
                        latest_ticket=latest_ticket,
                        total_tickets=len(tickets),
                        summary=summary_text,
                        historical_analysis=cached_analysis.overall_analysis,
                        assessment_analyses=assessment_analyses,
                        status="success",
                        cached=True,
                        processing_time=cached_analysis.processing_time_seconds,
                        generated_at=cached_analysis.created_at.isoformat() if cached_analysis.created_at else None
                    )
        
        # Generate new analysis
        import time
        start_time = time.time()
        
        # Generate summary for latest ticket
        orchestrator = get_orchestrator()
        latest_summary = orchestrator.generate_summary(latest_ticket, member_id=request.user_id)
        
        # Generate historical analysis if user has multiple tickets
        historical_analysis = ""
        assessment_analyses = []
        
        if len(tickets) > 1:
            logger.info(f"Generating historical analysis for {len(tickets)} tickets...")
            analysis_service = get_historical_analysis_service()
            result = analysis_service.analyze_historical_trends(
                tickets=tickets,
                latest_summary=latest_summary,
                member_id=request.user_id
            )
            historical_analysis = result.get('overall_analysis', '')
            assessment_analyses = [
                AssessmentAnalysis(**analysis) for analysis in result.get('assessment_analyses', [])
            ]
        else:
            historical_analysis = "This is the user's first assessment. No historical data available for comparison."
        
        processing_time = time.time() - start_time
        
        return UserSummaryResponse(
            user_id=request.user_id,
            latest_ticket=latest_ticket,
            total_tickets=len(tickets),
            summary=latest_summary,
            historical_analysis=historical_analysis,
            assessment_analyses=assessment_analyses,
            status="success",
            cached=False,
            processing_time=processing_time,
            generated_at=time.strftime('%Y-%m-%dT%H:%M:%S')
        )
        
    except HTTPException:
        raise
    except ValueError as e:
        logger.error(f"Validation error: {e}")
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.exception(f"Error generating historical analysis for {request.user_id}")
        
        # Provide more specific error messages for common issues
        error_msg = str(e).lower()
        if 'connection' in error_msg or 'nodename' in error_msg or 'network' in error_msg:
            raise HTTPException(
                status_code=503,
                detail="Unable to connect to OpenAI API. Please check your internet connection and try again."
            )
        elif 'timeout' in error_msg:
            raise HTTPException(
                status_code=504,
                detail="Request to OpenAI API timed out. Please try again."
            )
        else:
            raise HTTPException(
                status_code=500, 
                detail="An unexpected error occurred. Please try again later."
            )


# ============================================================================
# JOB-BASED ASYNC ENDPOINTS (Redis Queue)
# ============================================================================

class JobResponse(BaseModel):
    """Response model for job submission."""
    job_id: str
    status: str = "queued"
    message: str


class JobStatusResponse(BaseModel):
    """Response model for job status."""
    job_id: str
    status: str
    message: str
    progress: int = 0
    created_at: Optional[str] = None
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


@router.post("/summary/generate-async", response_model=JobResponse)
async def generate_summary_async(request: SummaryRequest) -> JobResponse:
    """
    Submit a summary generation job to the queue.
    
    Args:
        request: Summary request with ticket number
        
    Returns:
        Job ID for polling status
    """
    try:
        from backend.core.job_queue import enqueue_summary_job
        
        logger.info(f"Submitting summary job for ticket {request.ticket_number}")
        job_id = enqueue_summary_job(request.ticket_number)
        
        return JobResponse(
            job_id=job_id,
            status="queued",
            message=f"Summary generation job submitted for ticket {request.ticket_number}"
        )
    except Exception as e:
        logger.exception(f"Error submitting summary job for ticket {request.ticket_number}")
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
        job_id = enqueue_historical_job(request.user_id)
        
        return JobResponse(
            job_id=job_id,
            status="queued",
            message=f"Historical analysis job submitted for user {request.user_id}"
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
        
        return JobStatusResponse(
            job_id=status.get("job_id", job_id),
            status=status.get("status", "unknown"),
            message=status.get("message", ""),
            progress=status.get("progress", 0),
            created_at=status.get("created_at"),
            started_at=status.get("started_at"),
            ended_at=status.get("ended_at"),
            result=status.get("result"),
            error=status.get("error")
        )
    except Exception as e:
        logger.exception(f"Error getting status for job {job_id}")
        raise HTTPException(status_code=500, detail=str(e))
