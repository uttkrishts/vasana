"""API routes for the Health Summary System."""

import logging
from typing import Dict, Any, List
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from backend.core.orchestrator import get_orchestrator
from backend.core.chat import get_chat_agent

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
    Generate a health summary with streaming updates.
    
    Args:
        request: Summary request with ticket number
        
    Returns:
        Server-sent events stream
    """
    async def event_generator():
        try:
            orchestrator = get_orchestrator()
            async for update in orchestrator.generate_summary_stream(request.ticket_number):
                yield f"data: {update}\n\n"
        except Exception as e:
            logger.exception(f"Error in streaming for ticket {request.ticket_number}")
            yield f"data: {{\"type\": \"error\", \"message\": \"{str(e)}\"}}\n\n"
    
    return StreamingResponse(event_generator(), media_type="text/event-stream")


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
