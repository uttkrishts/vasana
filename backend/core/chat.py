"""Chat functionality for interacting with generated health summaries."""

import json
import logging
from typing import Dict, List, Optional

from langchain_community.callbacks import get_openai_callback
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from backend.config.settings import settings
from backend.core.agents.summary_store import get_summary_store
from backend.core.data import fetch_ticket_data, format_ticket_data
from backend.core.data.formatter import make_serializable
from backend.core.prompts import PROMPTS

logger = logging.getLogger(__name__)


# Data retrieval tools for chat agent
@tool
def get_vitals_data(ticket_number: int) -> str:
    """
    Retrieve detailed vitals data for a ticket.
    Use this when user asks about specific vital measurements like blood pressure, heart rate, body composition, etc.

    Args:
        ticket_number: The patient ticket number

    Returns:
        JSON string with vitals data
    """
    try:
        raw_data = fetch_ticket_data(ticket_number)
        vitals = raw_data.get("vitals")
        if vitals:
            return json.dumps(make_serializable(vitals), ensure_ascii=False, indent=2)
        return "No vitals data found for this ticket."
    except Exception as e:
        logger.error(f"Error fetching vitals: {e}")
        return f"Error retrieving vitals data: {str(e)}"


@tool
def get_lab_results(ticket_number: int) -> str:
    """
    Retrieve analyzed laboratory report summaries from the summary store.
    Use this when user asks about specific lab values, blood work, metabolic panel, lab reports, etc.

    Note: This retrieves the physician-analyzed lab report summaries that were generated during
    the clinical summary creation process.

    Args:
        ticket_number: The patient ticket number

    Returns:
        Analyzed lab report summaries from physician review
    """
    try:
        store = get_summary_store()

        # Look for labs_report references in the store
        # The supervisor stores this during summary generation
        all_refs = store.list_references(prefix="labs_report")

        if not all_refs:
            return "No lab report analyses found. Lab reports may not have been processed yet."

        # Get the most recent labs analysis
        # Assuming the last one is the most recent for this session
        latest_ref = all_refs[-1]
        analyzed_labs = store.resolve(latest_ref)

        if analyzed_labs:
            return json.dumps(
                make_serializable(analyzed_labs), ensure_ascii=False, indent=2
            )

        return "Lab report reference found but content could not be retrieved."
    except Exception as e:
        logger.error(f"Error retrieving lab analysis from store: {e}")
        return f"Error retrieving lab results: {str(e)}"


@tool
def get_cpet_data(ticket_number: int) -> str:
    """
    Retrieve detailed CPET (Cardiopulmonary Exercise Test) data including full matrix.
    Use this when user asks about VO2 max, exercise capacity, heart rate response, detailed CPET metrics, etc.

    Args:
        ticket_number: The patient ticket number

    Returns:
        JSON string with CPET summary and matrix data
    """
    try:
        raw_data = fetch_ticket_data(ticket_number)
        cpet = raw_data.get("cpet_summary")
        if cpet:
            return json.dumps(make_serializable(cpet), ensure_ascii=False, indent=2)
        return "No CPET data found for this ticket."
    except Exception as e:
        logger.error(f"Error fetching CPET: {e}")
        return f"Error retrieving CPET data: {str(e)}"


@tool
def get_imaging_data(ticket_number: int) -> str:
    """
    Retrieve detailed imaging data (X-ray and ultrasound findings).
    Use this when user asks about imaging results, radiology findings, X-ray or ultrasound details.

    Args:
        ticket_number: The patient ticket number

    Returns:
        JSON string with imaging data
    """
    try:
        raw_data = fetch_ticket_data(ticket_number)
        imaging = {
            "xray": raw_data.get("xray"),
            "ultrasound": raw_data.get("ultrasound"),
        }
        return json.dumps(make_serializable(imaging), ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Error fetching imaging: {e}")
        return f"Error retrieving imaging data: {str(e)}"


@tool
def get_all_assessment_data(ticket_number: int) -> str:
    """
    Retrieve ALL raw assessment data for a ticket.
    Use this when user asks for comprehensive details or multiple assessment types.

    Args:
        ticket_number: The patient ticket number

    Returns:
        JSON string with all assessment data
    """
    try:
        raw_data = fetch_ticket_data(ticket_number)
        assessment_items = format_ticket_data(raw_data)
        return json.dumps(
            make_serializable(assessment_items), ensure_ascii=False, indent=2
        )
    except Exception as e:
        logger.error(f"Error fetching all data: {e}")
        return f"Error retrieving assessment data: {str(e)}"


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

    def __init__(self):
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
            get_lab_results,
            get_cpet_data,
            get_imaging_data,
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

        try:
            # Create ReAct agent with tools (no state_modifier parameter)
            agent = create_react_agent(model=self.model, tools=self.tools)

            # Build context message with system prompt and summary
            # Build dynamic context
            context_message = self.system_prompt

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
            messages = [SystemMessage(content=context_message)]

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
