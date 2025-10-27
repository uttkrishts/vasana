"""API routes for the Health Summary System."""

import logging
from typing import Dict, Any, List
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse, Response
from pydantic import BaseModel, Field
from backend.core.orchestrator import get_orchestrator
from backend.core.chat import get_chat_agent
from backend.core.services import get_s3_service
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
