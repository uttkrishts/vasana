"""Main orchestration logic for the health summary system."""

import logging
from typing import Dict, Any, AsyncGenerator
import json
from backend.core.data import fetch_ticket_data, format_ticket_data
from backend.core.agents import build_supervisor
from backend.core.agents.summary_store import reset_summary_store, get_summary_store

logger = logging.getLogger(__name__)


class HealthSummaryOrchestrator:
    """Orchestrates the end-to-end health summary generation process."""
    
    def __init__(self):
        """Initialize the orchestrator."""
        self.supervisor = None
    
    def _get_supervisor(self):
        """Lazy load supervisor agent."""
        if self.supervisor is None:
            logger.info("Building supervisor agent...")
            self.supervisor = build_supervisor()
        return self.supervisor
    
    def generate_summary(self, ticket_number: int) -> str:
        """
        Generate a health summary for a ticket number.
        
        Args:
            ticket_number: Patient ticket number
            
        Returns:
            Generated clinical summary
        """
        logger.info(f"🚀 Starting summary generation for ticket {ticket_number}")
        
        # Clear summary store for new request
        reset_summary_store()
        logger.info("Summary store cleared for new request")
        
        # Step 1: Fetch all data
        logger.info("Step 1: Fetching ticket data...")
        raw_data = fetch_ticket_data(ticket_number)
        
        # Step 2: Format data into assessment items
        logger.info("Step 2: Formatting assessment items...")
        assessment_items = format_ticket_data(raw_data)
        
        # Step 3: Prepare agent input
        logger.info("Step 3: Preparing agent input...")
        agent_input = {
            "role": "user",
            "content": f"Generate a comprehensive clinical summary for ticket {ticket_number}.\n\nAssessment Data:\n{json.dumps(assessment_items, ensure_ascii=False)}"
        }
        
        # Step 4: Run through supervisor
        logger.info("Step 4: Processing through multi-agent system...")
        supervisor = self._get_supervisor()
        
        final_result = ""
        chunk_count = 0
        for chunk in supervisor.stream({"messages": [agent_input]}):
            chunk_count += 1
            logger.debug(f"Received chunk {chunk_count}: {list(chunk.keys())}")
            logger.debug(f"Raw chunk data: {chunk}")
            
            # LangGraph agent structure uses 'agent' key for agent responses
            if "agent" in chunk:
                logger.debug(f"Agent chunk keys: {list(chunk['agent'].keys())}")
                if "messages" in chunk["agent"]:
                    messages = chunk["agent"]["messages"]
                    logger.debug(f"Found {len(messages)} messages in agent chunk")
                    if messages:
                        last_message = messages[-1]
                        logger.debug(f"Last message type: {type(last_message).__name__}")
                        
                        # Handle both dict and AIMessage objects
                        if hasattr(last_message, 'content'):
                            content = last_message.content
                            logger.debug(f"Extracted content length: {len(content)}")
                            # Only update if not a tool call (tool calls have empty content)
                            if content and not (hasattr(last_message, 'tool_calls') and last_message.tool_calls):
                                final_result = content
                        elif isinstance(last_message, dict):
                            content = last_message.get("content", "")
                            if content:
                                final_result = content
            
            # Check tools responses
            elif "tools" in chunk:
                logger.debug("Tools chunk - skipping")
            
            # Check for end node
            elif "__end__" in chunk:
                logger.debug("Reached end node")
        
        logger.info(f"Processed {chunk_count} chunks. Final result length: {len(final_result)}")
        if not final_result:
            logger.warning("⚠️  No content extracted from agent responses!")
        
        # Log summary store statistics
        store = get_summary_store()
        logger.info(f"📊 Summary store used {store.size()} references during processing")
        
        logger.info(f"✅ Summary generation complete for ticket {ticket_number}")
        return final_result
    
    async def generate_summary_stream(self, ticket_number: int) -> AsyncGenerator[Dict[str, Any], None]:
        """
        Generate a health summary with streaming updates.
        
        Args:
            ticket_number: Patient ticket number
            
        Yields:
            Status updates and final summary
        """
        logger.info(f"🚀 Starting streaming summary generation for ticket {ticket_number}")
        
        # Clear summary store for new request
        reset_summary_store()
        logger.info("Summary store cleared for new streaming request")
        
        try:
            # Fetch data
            yield {"type": "status", "message": "Fetching ticket data..."}
            raw_data = fetch_ticket_data(ticket_number)
            
            # Format data
            yield {"type": "status", "message": "Formatting assessment items..."}
            assessment_items = format_ticket_data(raw_data)
            
            # Process through agents
            yield {"type": "status", "message": "Processing through multi-agent system..."}
            
            agent_input = {
                "role": "user",
                "content": f"Generate a comprehensive clinical summary for ticket {ticket_number}.\n\nAssessment Data:\n{json.dumps(assessment_items, ensure_ascii=False)}"
            }
            
            supervisor = self._get_supervisor()
            
            for chunk in supervisor.stream({"messages": [agent_input]}):
                if "supervisor" in chunk and "messages" in chunk["supervisor"]:
                    messages = chunk["supervisor"]["messages"]
                    if messages and messages[-1].get("role") == "assistant":
                        yield {
                            "type": "chunk",
                            "content": messages[-1].get("content", "")
                        }
            
            yield {"type": "complete", "message": "Summary generation complete"}
            
        except Exception as e:
            logger.exception(f"Error generating summary for ticket {ticket_number}")
            yield {"type": "error", "message": str(e)}


# Singleton instance
_orchestrator = None


def get_orchestrator() -> HealthSummaryOrchestrator:
    """Get the global orchestrator instance."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = HealthSummaryOrchestrator()
    return _orchestrator
