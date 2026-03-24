"""Main orchestration logic for the health summary system."""

import hashlib
import json
import logging
import time

from langgraph.graph.state import CompiledStateGraph

from backend.core.agents import build_supervisor
from backend.core.agents.summary_store import get_summary_store, reset_summary_store
from backend.core.data import fetch_ticket_data, format_ticket_data
from backend.core.services.database_service import db_integration_service

logger = logging.getLogger(__name__)


class HealthSummaryOrchestrator:
    """Orchestrates the end-to-end health summary generation process."""

    def __init__(self):
        """Initialize the orchestrator."""
        self.supervisor = None

    def _get_supervisor(self, for_member: bool = False) -> "CompiledStateGraph":
        """Lazy load supervisor agent."""
        if self.supervisor is None:
            logger.info("Building supervisor agent...")
            self.supervisor = build_supervisor(for_member=for_member)
        return self.supervisor

    def generate_summary(
        self,
        ticket_number: int,
        member_id: str = None,
        event_id: str | None = None,
        force_generate: bool = False,
        for_member: bool = False,
        token_callback=None,
    ) -> str:
        """
        Generate a health summary for a ticket number.
        Checks database cache first, generates new summary if not found.

        Args:
            ticket_number: Patient ticket number
            member_id: Optional member ID (will be extracted from ticket if not provided)
            force_generate: Force regeneration of summary

        Returns:
            Generated clinical summary
        """
        # Clear summary store for new request
        reset_summary_store()
        cached = False
        logger.info("Summary store cleared for new request")

        logger.info(f"🚀 Starting summary generation for ticket {ticket_number}")
        start_time = time.time()

        # Step 1: Fetch all data to get member_id and check cache
        logger.info("Step 1: Fetching ticket data...")
        raw_data = fetch_ticket_data(ticket_number)

        # Extract member_id from ticket data if not provided
        if not member_id:
            member_id = str(raw_data.get("member_id", ""))
            if not member_id:
                logger.warning(
                    f"Could not extract member_id from ticket {ticket_number}"
                )
                member_id = f"ticket_{ticket_number}"  # Fallback

        logger.info(f"Processing summary for member_id: {member_id}")

        # Step 2: Check if summary already exists in database
        logger.info("Step 2: Checking database cache...")

        # Create source data hash for cache validation
        source_hash = hashlib.sha256(str(raw_data).encode()).hexdigest()

        # Check if cached summary exists and is up-to-date
        if not force_generate:
            existing_summary = db_integration_service.summary_service.get_summary(
                member_id, ticket_number, for_member, event_id
            )
            if existing_summary and existing_summary.source_data_hash == source_hash:
                cached = True
                logger.info(
                    f"✅ Found cached summary for ticket {ticket_number} (member: {member_id})"
                )
                return existing_summary.summary_text, cached

        logger.info(
            "No cached summary found or data has changed. Generating new summary..."
        )

        # Step 2: Format data into assessment items
        logger.info("Step 2: Formatting assessment items...")
        assessment_items = format_ticket_data(raw_data)

        # Step 3: Prepare agent input
        logger.info("Step 3: Preparing agent input...")
        agent_input = {
            "role": "user",
            "content": f"Generate a comprehensive clinical summary for ticket {ticket_number}.\n\nAssessment Data:\n{json.dumps(assessment_items, ensure_ascii=False)}",
        }

        # Step 4: Run through supervisor
        logger.info("Step 4: Processing through multi-agent system...")
        supervisor = self._get_supervisor(for_member=for_member)

        # Set run context so worker background threads can read member_id + ticket_number
        store = get_summary_store()
        store.set_run_context(member_id, ticket_number)
        logger.debug(f"Run context set: member={member_id}, ticket={ticket_number}")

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
                        logger.debug(
                            f"Last message type: {type(last_message).__name__}"
                        )

                        # Handle both dict and AIMessage objects
                        if hasattr(last_message, "content"):
                            content = last_message.content
                            logger.debug(f"Extracted content length: {len(content)}")
                            # Only update if not a tool call (tool calls have empty content)
                            if content and not (
                                hasattr(last_message, "tool_calls")
                                and last_message.tool_calls
                            ):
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

        logger.info(
            f"Processed {chunk_count} chunks. Final result length: {len(final_result)}"
        )
        if not final_result:
            logger.warning("⚠️  No content extracted from agent responses!")
            return "Error: No summary content generated"

        # Log summary store statistics
        store = get_summary_store()
        logger.info(
            f"📊 Summary store used {store.size()} references during processing"
        )

        # Step 5: Store generated summary in database
        processing_time = time.time() - start_time
        logger.info(
            f"Step 5: Storing summary in database (processing time: {processing_time:.2f}s)..."
        )

        try:
            stored_summary = db_integration_service.store_summary_result(
                member_id=member_id,
                ticket_number=ticket_number,
                summary_text=final_result,
                source_data=raw_data,
                processing_time=processing_time,
                for_member=for_member,
                event_id=event_id,
                input_tokens=token_callback.prompt_tokens if token_callback else None,
                output_tokens=(
                    token_callback.completion_tokens if token_callback else None
                ),
                total_cost=token_callback.total_cost if token_callback else None,
            )
            logger.info(f"✅ Summary stored in database with ID: {stored_summary.id}")

            # Backfill summary_id FK on all expert worker analyses saved during this run
            db_integration_service.link_worker_analyses_to_summary(
                member_id=member_id,
                ticket_number=ticket_number,
                summary_id=stored_summary.id,
            )
        except Exception as e:
            logger.error(f"⚠️  Failed to store summary in database: {e}")
            # Continue anyway - don't fail the request if database storage fails

        logger.info(
            f"✅ Summary generation complete for ticket {ticket_number} (member: {member_id})"
        )
        return final_result, cached


# Singleton instance
_orchestrator = None


def get_orchestrator() -> HealthSummaryOrchestrator:
    """Get the global orchestrator instance."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = HealthSummaryOrchestrator()
    return _orchestrator
