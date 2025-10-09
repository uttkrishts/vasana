"""Chat functionality for interacting with generated health summaries."""

import logging
import json
from typing import List, Dict
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent
from backend.config.settings import settings
from backend.core.data import fetch_ticket_data, format_ticket_data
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
            return json.dumps(vitals, ensure_ascii=False, indent=2)
        return "No vitals data found for this ticket."
    except Exception as e:
        logger.error(f"Error fetching vitals: {e}")
        return f"Error retrieving vitals data: {str(e)}"


@tool
def get_lab_results(ticket_number: int) -> str:
    """
    Retrieve detailed laboratory results for a ticket.
    Use this when user asks about specific lab values, blood work, metabolic panel, etc.
    
    Args:
        ticket_number: The patient ticket number
        
    Returns:
        JSON string with lab documents data
    """
    try:
        raw_data = fetch_ticket_data(ticket_number)
        documents = raw_data.get("documents", [])
        if documents:
            return json.dumps(documents, ensure_ascii=False, indent=2)
        return "No lab results found for this ticket."
    except Exception as e:
        logger.error(f"Error fetching labs: {e}")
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
            return json.dumps(cpet, ensure_ascii=False, indent=2)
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
            "ultrasound": raw_data.get("ultrasound")
        }
        return json.dumps(imaging, ensure_ascii=False, indent=2)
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
        return json.dumps(assessment_items, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Error fetching all data: {e}")
        return f"Error retrieving assessment data: {str(e)}"


class HealthSummaryChatAgent:
    """Chat agent for answering questions about health summaries with data retrieval capabilities."""
    
    def __init__(self):
        """Initialize the chat agent with tools."""
        self.model = ChatOpenAI(
            api_key=settings.openai.api_key,
            model=settings.openai.model_supervisor,
            temperature=0.3
        )
        
        # Create tools list
        self.tools = [
            get_vitals_data,
            get_lab_results,
            get_cpet_data,
            get_imaging_data,
            get_all_assessment_data
        ]
        
        # Get system prompt from templates
        self.system_prompt = PROMPTS["chat_agent"]
    
    def chat(self, user_message: str, summary_context: str, ticket_number: int, conversation_history: List[Dict[str, str]] = None) -> str:
        """
        Process a chat message and return a response with data retrieval capabilities.
        
        Args:
            user_message: The user's question or message
            summary_context: The generated clinical summary
            ticket_number: Patient ticket number for data retrieval
            conversation_history: Previous messages in the conversation
            
        Returns:
            Assistant's response
        """
        try:
            # Create ReAct agent with tools (no state_modifier parameter)
            agent = create_react_agent(
                model=self.model,
                tools=self.tools
            )
            
            # Build context message with system prompt and summary
            context_message = f"""{self.system_prompt}

Here is the clinical summary for ticket {ticket_number}:

{summary_context}

You can retrieve additional detailed data using the available tools if needed to answer the user's question."""
            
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
            current_message = f"[Ticket: {ticket_number}] {user_message}"
            messages.append(HumanMessage(content=current_message))
            
            # Get response from ReAct agent
            logger.info(f"Processing chat message for ticket {ticket_number} with {len(messages)} messages in context")
            
            # Run agent
            result = agent.invoke({"messages": messages})
            
            # Extract final response
            if "messages" in result and result["messages"]:
                last_message = result["messages"][-1]
                if hasattr(last_message, 'content'):
                    return last_message.content
                elif isinstance(last_message, dict):
                    return last_message.get("content", "")
            
            return "I apologize, but I couldn't generate a response. Please try again."
            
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
