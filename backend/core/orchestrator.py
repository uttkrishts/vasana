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
        Generate a health summary with rich, immersive streaming updates.
        
        Args:
            ticket_number: Patient ticket number
            
        Yields:
            Status updates with progress, emojis, and context
        """
        import time
        start_time = time.time()
        
        logger.info(f"🚀 Starting streaming summary generation for ticket {ticket_number}")
        
        # Clear summary store for new request
        reset_summary_store()
        
        try:
            # Step 1: Fetch data
            yield {
                "type": "progress",
                "step": 1,
                "total_steps": 5,
                "message": "🔍 Fetching patient data from database...",
                "detail": "Retrieving vitals, labs, imaging, and assessment history",
                "progress": 10
            }
            
            raw_data = fetch_ticket_data(ticket_number)
            
            yield {
                "type": "progress",
                "step": 1,
                "total_steps": 5,
                "message": "✅ Patient data retrieved successfully",
                "progress": 20
            }
            
            # Step 2: Format data
            yield {
                "type": "progress",
                "step": 2,
                "total_steps": 5,
                "message": "📋 Processing assessment data...",
                "detail": "Organizing vitals, CPET, imaging, and lab reports",
                "progress": 30
            }
            
            assessment_items = format_ticket_data(raw_data)
            assessment_count = len(assessment_items)
            
            yield {
                "type": "progress",
                "step": 2,
                "total_steps": 5,
                "message": f"✅ Prepared {assessment_count} assessments for analysis",
                "progress": 40
            }
            
            # Step 3: Analyze assessments
            yield {
                "type": "progress",
                "step": 3,
                "total_steps": 5,
                "message": "🧠 Analyzing assessments in parallel...",
                "detail": "Wellness, behavior, physical exams, and lab reports",
                "progress": 50
            }
            
            agent_input = {
                "role": "user",
                "content": f"Generate a comprehensive clinical summary for ticket {ticket_number}.\n\nAssessment Data:\n{json.dumps(assessment_items, ensure_ascii=False)}"
            }
            
            supervisor = self._get_supervisor()
            
            # Step 4: Generate clinical summary
            yield {
                "type": "progress",
                "step": 4,
                "total_steps": 5,
                "message": "📝 Generating clinical summary...",
                "detail": "Synthesizing findings and recommendations",
                "progress": 65
            }
            
            # Track last yield time for heartbeats during long operations
            last_yield_time = time.time()
            
            for chunk in supervisor.stream({"messages": [agent_input]}):
                # Send heartbeat if 20 seconds passed since last yield
                current_time = time.time()
                if current_time - last_yield_time > 20:
                    yield {"type": "heartbeat"}
                    last_yield_time = current_time
                
                # Check for tool calls
                if "tools" in chunk:
                    # Extract tool name if available
                    if chunk["tools"].get("messages"):
                        for msg in chunk["tools"]["messages"]:
                            tool_name = getattr(msg, 'name', 'tool')
                            if tool_name == 'parallel_assessment_batch_worker':
                                yield {
                                    "type": "progress",
                                    "step": 3,
                                    "total_steps": 5,
                                    "message": "⚡ Processing all assessments concurrently...",
                                    "detail": "Fast parallel analysis in progress",
                                    "progress": 55
                                }
                                last_yield_time = time.time()
                            elif 'plan_expert' in tool_name:
                                yield {
                                    "type": "progress",
                                    "step": 4,
                                    "total_steps": 5,
                                    "message": "👨‍⚕️ Clinical expert reviewing findings...",
                                    "detail": "Integrating assessment results",
                                    "progress": 70
                                }
                                last_yield_time = time.time()
                            elif 'nutrition_expert' in tool_name:
                                yield {
                                    "type": "progress",
                                    "step": 5,
                                    "total_steps": 5,
                                    "message": "🥗 Nutrition expert creating recommendations...",
                                    "detail": "Tailoring nutrition plan to findings",
                                    "progress": 85
                                }
                                last_yield_time = time.time()
                
                # Check for agent responses
                if "agent" in chunk and "messages" in chunk["agent"]:
                    messages = chunk["agent"]["messages"]
                    if messages:
                        last_message = messages[-1]
                        if hasattr(last_message, 'content') and last_message.content:
                            # Streaming the final summary
                            yield {
                                "type": "content",
                                "content": last_message.content,
                                "progress": 95
                            }
                            last_yield_time = time.time()
            
            # Step 5: Complete
            elapsed_time = time.time() - start_time
            yield {
                "type": "complete",
                "message": f"🎉 Clinical summary generated successfully in {elapsed_time:.1f}s",
                "progress": 100,
                "elapsed_time": elapsed_time
            }
            
        except Exception as e:
            logger.exception(f"Error generating summary for ticket {ticket_number}")
            yield {
                "type": "error",
                "message": f"❌ Error: {str(e)}",
                "detail": "Please try again or contact support if the issue persists"
            }


# Singleton instance
_orchestrator = None


def get_orchestrator() -> HealthSummaryOrchestrator:
    """Get the global orchestrator instance."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = HealthSummaryOrchestrator()
    return _orchestrator
