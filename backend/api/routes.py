"""API routes for the Health Summary System."""

import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from backend.core.chat import get_chat_agent
from backend.core.orchestrator import get_orchestrator
from backend.core.services import get_user_service
from backend.core.services.database_service import db_integration_service
from backend.core.services.pdf_extractor import PDFExtractor
from backend.core.services.retriever_service import VectorStore

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["health-summary"])


@router.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "health-summary-system"}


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
    assessment_analyses: List[AssessmentAnalysis] = Field(
        default_factory=list,
        description="Individual analyses for each assessment type across all tickets",
    )
    status: str = "success"
    cached: bool = Field(
        default=False, description="Whether the response was served from cache"
    )
    processing_time: Optional[float] = Field(
        default=None, description="Processing time in seconds"
    )
    generated_at: Optional[str] = Field(
        default=None, description="Timestamp when content was generated"
    )


class ChatMessage(BaseModel):
    """Single chat message."""

    role: str = Field(description="Message role: 'user' or 'assistant'")
    content: str = Field(description="Message content")


class UserChatRequest(BaseModel):
    """Request model for user-based chat interaction."""

    user_id: str = Field(description="User/Patient ID")
    message: str = Field(description="User message/question")
    session_id: Optional[str] = Field(
        default=None, description="Optional session ID for conversation tracking"
    )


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
            "message": (
                f"User found with {ticket_count} ticket(s)"
                if is_valid
                else "User not found"
            ),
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
            "status": "success",
        }

    except ValueError as e:
        logger.error(f"Validation error: {e}")
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.exception(f"Error fetching tickets for user {user_id}")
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

        # Fetch context summary + historical analysis from DB (by convo's context ids)
        summary = db_integration_service.summary_service.get_latest_summary(
            request.user_id
        )
        historical = db_integration_service.historical_service.get_latest_analysis(
            request.user_id
        )

        if not summary and not historical:
            raise HTTPException(
                status_code=400, detail="Summary and historical context missing"
            )

        from backend.core.data.ingestion import fetch_vasana_type

        vasana_type = fetch_vasana_type(request.user_id)
        logger.info(f"Vasana type for user {request.user_id}: {vasana_type}")

        # Get/create active conversation (now including session_id)
        conversation = db_integration_service.chat_service.get_or_create_conversation(
            member_id=request.user_id,
            session_id=request.session_id,
            context_summary_id=summary.id if summary else None,
            context_historical_id=historical.id if historical else None,
        )

        # Convert DB messages into role/content format for LLM
        history_messages = []
        db_messages = db_integration_service.chat_service.get_conversation_history(
            conversation.id
        )
        for msg in db_messages:
            history_messages.append({"role": msg.role, "content": msg.content})

        # Save incoming user message first
        db_integration_service.chat_service.add_message(
            conversation_id=conversation.id, role="user", content=request.message
        )

        # Send to chat agent — ticket_number intentionally omitted (passed as None)
        chat_agent = get_chat_agent()
        result = chat_agent.chat(
            user_message=request.message,
            summary_context=summary.summary_text if summary else "",
            historical_analysis=historical.overall_analysis if historical else "",
            conversation_history=history_messages,
            vasana_type=vasana_type,
        )

        # Extract response and metadata
        response = result["response"]
        token_usage = result["token_usage"]
        processing_time_ms = result["processing_time_ms"]
        model_used = result["model_used"]

        # Save assistant response with metadata
        db_integration_service.chat_service.add_message(
            conversation_id=conversation.id,
            role="assistant",
            content=response,
            input_tokens=token_usage["input_tokens"],
            output_tokens=token_usage["output_tokens"],
            processing_time_ms=processing_time_ms,
            model_used=model_used,
        )

        return {
            "session_id": request.session_id,
            "response": response,
            "token_usage": token_usage,
            "processing_time_ms": processing_time_ms,
            "model_used": model_used,
            "status": "success",
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Error in user chat for user {request.user_id}")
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
                status_code=404, detail=f"No tickets found for user {request.user_id}"
            )

        # Get latest ticket number
        latest_ticket = tickets[0]["ticket_number"]
        logger.info(f"Latest ticket for user {request.user_id}: {latest_ticket}")

        # Check if we have cached summary first (unless force regenerate)
        if not request.force_regenerate:
            # Try to get cached summary from database
            from backend.core.services.database_service import db_integration_service

            cached_summary = db_integration_service.summary_service.get_summary(
                request.user_id, latest_ticket
            )

            if cached_summary:
                logger.info(
                    f"Returning cached summary for user {request.user_id}, ticket {latest_ticket}"
                )
                return UserSummaryResponse(
                    user_id=request.user_id,
                    latest_ticket=latest_ticket,
                    total_tickets=len(tickets),
                    summary=cached_summary.summary_text,
                    historical_analysis="",  # Empty by default, use /historical endpoint to generate
                    status="success",
                    cached=True,
                    processing_time=cached_summary.processing_time_seconds,
                    generated_at=(
                        cached_summary.created_at.isoformat()
                        if cached_summary.created_at
                        else None
                    ),
                )

        # Generate new summary
        import time

        start_time = time.time()
        latest_summary = get_orchestrator().generate_summary(
            latest_ticket,
            member_id=request.user_id,
            force_generate=request.force_regenerate,
        )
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
            generated_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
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
        if (
            "connection" in error_msg
            or "nodename" in error_msg
            or "network" in error_msg
        ):
            raise HTTPException(
                status_code=503,
                detail="Unable to connect to OpenAI API. Please check your internet connection and try again.",
            )
        elif "timeout" in error_msg:
            raise HTTPException(
                status_code=500,
                detail="An unexpected error occurred. Please try again later.",
            )
        else:
            raise HTTPException(
                status_code=500, detail=f"Internal server error: {str(e)}"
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

        return JobStatusResponse(
            job_id=status.get("job_id", job_id),
            status=status.get("status", "unknown"),
            message=status.get("message", ""),
            progress=status.get("progress", 0),
            created_at=status.get("created_at"),
            started_at=status.get("started_at"),
            ended_at=status.get("ended_at"),
            result=status.get("result"),
            error=status.get("error"),
        )
    except Exception as e:
        logger.exception(f"Error getting status for job {job_id}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# VECTOR STORE
# ============================================================================
extractor = PDFExtractor()
store = VectorStore()


@router.post("/vector-store/upload/")
async def upload_document(files: List[UploadFile] = File(...)):
    responses = []
    for file in files:
        try:
            filename = file.filename.lower()
            file_bytes = await file.read()

            # --- 1. PDF CHECK ONLY ---
            if filename.endswith(".pdf"):
                # Use your PDF extractor
                result = extractor.extract_from_bytes(
                    file_bytes, filename=file.filename
                )
                text = result.markdown_text or result.original_text

            else:
                # --- 2. EVERYTHING ELSE = TREAT AS TEXT ---
                try:
                    text = file_bytes.decode("utf-8", errors="replace")
                except Exception:
                    responses.append(
                        {
                            "filename": file.filename,
                            "status": "failed",
                            "reason": "File is not valid text (unable to decode UTF-8)",
                        }
                    )
                    continue

            metadata = {"filename": file.filename}

            result = store.add_document(text=text, metadata=metadata)

            responses.append(
                {
                    "filename": file.filename,
                    "status": "success",
                    "chunks_added": result["added_chunks"],
                    "metadata": metadata,
                }
            )

        except Exception as e:
            responses.append(
                {"filename": file.filename, "status": "error", "reason": str(e)}
            )

    return {
        "total_files": len(files),
        "processed": len(responses),
        "results": responses,
    }


@router.get("/vector-store/search")
async def search_vector_store(query: str, k: int = 3, filter: Optional[str] = None):
    try:
        filter_dict: Dict = {}

        # Parse filter JSON if provided
        if filter:
            import json

            try:
                filter_dict = json.loads(filter)
            except json.JSONDecodeError:
                raise HTTPException(status_code=400, detail="Invalid filter JSON")

        # Decide search mode
        if filter_dict:
            results = store.filter(query=query, filter_dict=filter_dict)
        else:
            results = store.search(query=query, k=k)

        return {
            "status": "success",
            "results": [
                {
                    "text": r.page_content,
                    "metadata": r.metadata,
                    "similarity_score": float(r.score),
                }
                for r in results
            ],
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
