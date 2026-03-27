"""API routes for the Health Summary System."""

import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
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
    for_member: bool = False
    event_id: Optional[str] = Field(
        description="event ID for event-based summaries", default=None
    )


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


class UserChatResponse(BaseModel):
    """Response model for user chat interaction."""

    session_id: Optional[str] = Field(
        default=None, description="Session ID for conversation tracking"
    )
    response: str = Field(description="Assistant's response")
    processing_time_ms: int = Field(description="Processing time in milliseconds")
    status: str = "success"


class ValidateUserRequest(BaseModel):
    """Request payload for validating a user against an event."""

    user_id: str = Field(description="User / member identifier")


class ValidateUserResponse(BaseModel):
    """Response model for event-based user validation."""

    user_id: str = Field(description="User / member identifier")
    is_valid: bool = Field(description="Whether the user is valid for the given event")
    message: str = Field(description="Validation status message")


@router.post("/users/validate", response_model=ValidateUserResponse)
async def validate_user(payload: ValidateUserRequest):
    """
    Validate whether a user exists, is not deleted,
    and is not a guest user.
    """
    try:
        user_service = get_user_service()

        user_service.validate_user(user_id=payload.user_id)

        return ValidateUserResponse(
            user_id=payload.user_id,
            is_valid=True,
            message="User is valid",
        )

    except ValueError as e:
        return ValidateUserResponse(
            user_id=payload.user_id,
            is_valid=False,
            message=str(e),
        )

    except Exception:
        logger.exception(f"Unexpected error validating user {payload.user_id}")
        raise HTTPException(
            status_code=500,
            detail="Internal server error",
        )


@router.post("/users/chat", response_model=UserChatResponse)
async def chat_with_user_summary(request: UserChatRequest) -> UserChatResponse:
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

        conversation = db_integration_service.chat_service.get_or_create_conversation(
            member_id=request.user_id,
            session_id=request.session_id,
            context_summary_id=summary.id if summary else None,
            context_historical_id=historical.id if historical else None,
        )

        if conversation.vasana_type is None:
            vasana_type = fetch_vasana_type(request.user_id)
            conversation = db_integration_service.chat_service.update_conversation(
                conversation.id, vasana_type=vasana_type
            )
        else:
            vasana_type = conversation.vasana_type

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

        db_integration_service.chat_service.generate_title_if_missing(conversation.id)

        # Send to chat agent — ticket_number intentionally omitted (passed as None)
        chat_agent = get_chat_agent()
        result = chat_agent.chat(
            user_message=request.message,
            summary_context=summary.summary_text if summary else "",
            historical_analysis=historical.overall_analysis if historical else "",
            conversation_history=history_messages,
            vasana_type=vasana_type,
            member_id=request.user_id,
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

        return UserChatResponse(
            session_id=request.session_id,
            response=response,
            processing_time_ms=processing_time_ms,
            status="success",
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Error in user chat for user {request.user_id}")
        raise HTTPException(status_code=500, detail=str(e))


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


from backend.core.services.drill_down_service import (
    get_full_analysis,
    get_grouped_drill_down,
)


class SectionResponse(BaseModel):
    heading: str
    content: str
    level: int


class SourceGroupResponse(BaseModel):
    source_id: int
    source_name: str
    source_category: str
    assessment_type: str
    focused_sections: list[SectionResponse]
    total_sections: int
    shown_sections: int


class GroupedDrillDownResponse(BaseModel):
    anchor_text: str
    groups: list[SourceGroupResponse]
    total_sources: int
    shown_sources: int
    remaining_sources: int


class FullAnalysisResponse(BaseModel):
    source_id: int
    source_name: str
    source_category: str
    assessment_type: str
    sections: list[SectionResponse]
    total_sections: int
    created_at: str | None = None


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
