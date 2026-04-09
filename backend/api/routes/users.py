"""User-related API routes: validation, chat, summary."""

import logging

from fastapi import APIRouter, HTTPException

from backend.api.schema.chat import UserChatRequest, UserChatResponse
from backend.api.schema.user import ValidateUserRequest, ValidateUserResponse
from backend.core.chat import get_chat_agent
from backend.core.services import get_user_service
from backend.core.services.database_service import db_integration_service

logger = logging.getLogger(__name__)

router = APIRouter(tags=["users"])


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
