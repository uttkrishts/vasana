"""Chat functionality for interacting with generated health summaries."""

import functools
import json
import logging
from typing import Dict, List, Optional

from langchain_community.callbacks import get_openai_callback
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import StructuredTool, tool
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from backend.config.settings import settings
from backend.core.agents.summary_store import get_summary_store
from backend.core.data import fetch_ticket_data
from backend.core.data.formatter import make_serializable
from backend.core.prompts import PROMPTS
from backend.core.services import get_user_service

logger = logging.getLogger(__name__)
user_service = get_user_service()


def inject_member_id(tool, **kwargs) -> StructuredTool:
    original_func = tool.func  # underlying Python function

    @functools.wraps(original_func)
    def wrapped(*args, **kargs):
        return original_func(*args, **kargs, **kwargs)

    return StructuredTool(
        name=tool.name,
        description=tool.description,
        func=wrapped,
        args_schema=tool.args_schema,
    )


def collect_ticket_data(member_id: int, fields: Optional[list[str]] = None) -> dict:
    """
    Universal ticket data collector.

    Args:
        member_id: user/patient id
        fields: list of fields to extract (None = return full formatted assessment)

    Returns:
        {
            "tickets": [
                {
                    "ticket_number": "...",
                    "data": {...}
                }
            ]
        }
    """
    try:
        tickets = user_service.get_user_tickets(member_id)
        ticket_numbers = [
            t.get("ticket_number") for t in tickets if t.get("ticket_number")
        ]

        if not ticket_numbers:
            return {"error": "No tickets found for this member."}

        results = []

        for ticket_no in ticket_numbers:
            try:
                ticket_data = fetch_ticket_data(ticket_no, fields=fields)
                results.append(ticket_data)
            except Exception as e:
                logger.error(f"Error processing ticket {ticket_no}: {e}")
                continue

        if not results:
            return {"error": "No relevant data found across tickets."}

        return {"tickets": results}

    except Exception as e:
        logger.error(f"Error collecting ticket data for member {member_id}: {e}")
        return {"error": "Unexpected error retrieving ticket data."}


# Data retrieval tools for chat agent


@tool
def get_labs_data(**kwargs) -> str:
    """
    Retrieve detailed labs data for a member.
    Use this when user asks about specific lab results, blood tests, metabolic panels, etc.

    Returns:
        JSON string with labs data
    """
    store = get_summary_store()
    print(store._store)
    lab_reports = store.list_references("lab_reports")
    print(f"Lab reports in summary store: {lab_reports}")
    if "error" in lab_reports:
        return None
    return json.dumps(make_serializable(lab_reports), ensure_ascii=False, indent=2)


@tool
def get_vitals_data(**kwargs) -> str:
    """
    Retrieve detailed vitals data for a member.
    Use this when user asks about specific vital measurements like blood pressure, heart rate, body composition, etc.

    Returns:
        JSON string with vitals data
    """
    data = collect_ticket_data(kwargs.get("member_id"), ["vitals"])
    if "error" in data:
        return data["error"]
    return json.dumps(make_serializable(data), ensure_ascii=False, indent=2)


@tool
def get_cpet_data(**kwargs) -> str:
    """
    Retrieve detailed CPET (Cardiopulmonary Exercise Test) data including full matrix.
    Use this when user asks about VO2 max, exercise capacity, heart rate response, detailed CPET metrics, etc.

    Returns:
        JSON string with CPET summary and matrix data
    """
    data = collect_ticket_data(kwargs.get("member_id"), ["cpet_summary"])
    if "error" in data:
        return data["error"]
    return json.dumps(make_serializable(data), ensure_ascii=False, indent=2)


@tool
def get_imaging_data(**kwargs) -> str:
    """
    Retrieve detailed imaging data (X-ray and ultrasound findings).
    Use this when user asks about imaging results, radiology findings, X-ray or ultrasound details.

    Returns:
        JSON string with imaging data
    """
    data = collect_ticket_data(kwargs.get("member_id"), ["xray", "ultrasound"])
    if "error" in data:
        return data["error"]
    return json.dumps(make_serializable(data), ensure_ascii=False, indent=2)


@tool
def get_all_assessment_data(**kwargs) -> str:
    """
    Retrieve ALL raw assessment data for a member.
    Use this when user asks for comprehensive details or multiple assessment types.

    Returns:
        JSON string with all assessment data
    """
    data = collect_ticket_data(
        kwargs.get("member_id"), None
    )  # None = full formatted assessment
    if "error" in data:
        return data["error"]
    return json.dumps(make_serializable(data), ensure_ascii=False, indent=2)


@tool
def search_vector_store(
    query: str, filename: Optional[str] = None, top_k: Optional[int] = 10
) -> str:
    """
    Search the vector store for vasana types information using a natural language query.

    Args:
        query: The user search query.
        top_k: Number of top results to return (default = 5).
        filename: Optional filename to filter search results (Only use filename if sure about filename.).

    Returns:
        JSON string with search results (filename and text snippet).
    """
    try:
        from backend.core.services.retriever_service import VectorStore

        logger.info(
            f"Searching vector store for query: {query} with top_k={top_k} and filename={filename}"
        )
        # Run similarity search
        store = VectorStore()

        if filename:
            results = store.filter(query=query, filter_dict={"filename": filename})
        else:
            results = store.search(query=query, k=top_k)

        formatted = []
        for r in results:
            formatted.append(
                {
                    "filename": (
                        r[0].metadata["filename"]
                        if "filename" in r[0].metadata
                        else "unknown"
                    ),
                    "score": float(r[1]),
                    "chunk": r[0].page_content,
                }
            )
        return json.dumps(formatted, ensure_ascii=False, indent=2)

    except Exception as e:
        logger.error(f"Vector search failed: {e}")
        return json.dumps({"error": f"Vector search failed: {str(e)}"})


class HealthSummaryChatAgent:
    """Chat agent for answering questions about health summaries with data retrieval capabilities."""

    def __init__(
        self,
    ):
        """Initialize the chat agent with tools."""
        self.model = ChatOpenAI(
            api_key=settings.openai.api_key,
            model=settings.openai.model_supervisor,
            temperature=0.3,
            timeout=settings.openai.timeout,
            max_retries=settings.openai.max_retries,
        )

        # Create tools list
        self.tools = [
            get_vitals_data,
            get_cpet_data,
            get_imaging_data,
            get_labs_data,
            get_all_assessment_data,
            search_vector_store,
        ]

        # Get system prompt from templates
        self.system_prompt = PROMPTS["chat_agent"]

    def chat(
        self,
        user_message: str,
        summary_context: str,
        historical_analysis: str,
        conversation_history: List[Dict[str, str]] = None,
        vasana_type: str = None,
        member_id: int = None,
    ) -> str:
        """
        Process a chat message and return a response with data retrieval capabilities.

        Args:
            user_message: The user's question or message
            summary_context: The generated clinical summary
            ticket_number: Patient ticket number for data retrieval
            conversation_history: Previous messages in the conversation
            vasana_type: Optional vasana type of the member

        Returns:
            Dict with:
            - response: Assistant's response string
            - token_usage: Dict with 'input_tokens', 'output_tokens', 'total_tokens', 'total_cost'
            - processing_time_ms: Processing time in milliseconds
            - model_used: Name of the model used
        """
        import time

        start_time = time.time()
        tools = []
        for tool in self.tools:
            (
                tools.append(inject_member_id(tool, member_id=member_id))
                if tool.func.__name__ != "search_vector_store"
                else tools.append(tool)
            )
            tools[-1].args.pop("member_id", None)

        try:
            # Create ReAct agent with tools (no state_modifier parameter)
            agent = create_react_agent(model=self.model, tools=tools)

            # Build context message with system prompt and summary
            # Build dynamic context
            context_message = ""

            if summary_context:
                context_message += (
                    f"\n\nHere is the clinical summary:\n{summary_context}"
                )

            if historical_analysis:
                context_message += (
                    f"\n\nHere is the historical analysis:\n{historical_analysis}"
                )

            if vasana_type:
                context_message += f"\n\nThe vasana type for this member is: {vasana_type} . Use this information to better tailor your responses."

            context_message += "\n\nYou can retrieve additional detailed data using the available tools if needed to answer the user's question."
            # Build message history starting with system context
            messages = [
                SystemMessage(content=self.system_prompt),
                HumanMessage(content=context_message),
            ]

            # Add conversation history if provided
            if conversation_history:
                for msg in conversation_history:
                    if msg["role"] == "user":
                        messages.append(HumanMessage(content=msg["content"]))
                    elif msg["role"] == "assistant":
                        messages.append(AIMessage(content=msg["content"]))

            # Add current user message with ticket context
            current_message = f"{user_message}"
            messages.append(HumanMessage(content=current_message))

            # Get response from ReAct agent with token tracking
            logger.info(
                f"Processing chat message with {len(messages)} messages in context"
            )
            # Run agent with callback for token tracking
            with get_openai_callback() as cb:
                result = agent.invoke({"messages": messages})

                # Extract token usage
                token_usage = {
                    "input_tokens": cb.prompt_tokens,
                    "output_tokens": cb.completion_tokens,
                    "total_tokens": cb.total_tokens,
                    "total_cost": cb.total_cost,
                }

                logger.info(f"Token usage: {token_usage}")

            # Extract final response
            response_text = ""
            if "messages" in result and result["messages"]:
                last_message = result["messages"][-1]
                if hasattr(last_message, "content"):
                    response_text = last_message.content
                elif isinstance(last_message, dict):
                    response_text = last_message.get("content", "")

            if not response_text:
                response_text = (
                    "I apologize, but I couldn't generate a response. Please try again."
                )

            # Calculate processing time in milliseconds
            processing_time_ms = int((time.time() - start_time) * 1000)

            return {
                "response": response_text,
                "token_usage": token_usage,
                "processing_time_ms": processing_time_ms,
                "model_used": self.model.model_name,
            }

        except Exception:
            logger.exception("Error processing chat message")
            raise


# Singleton instance
_chat_agent = None


def get_chat_agent() -> HealthSummaryChatAgent:
    """Get the global chat agent instance."""
    global _chat_agent
    if _chat_agent is None:
        _chat_agent = HealthSummaryChatAgent()
    return _chat_agent
