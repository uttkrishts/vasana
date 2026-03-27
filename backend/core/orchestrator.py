"""Main orchestration logic for the health summary system."""

import hashlib
import json
import logging
import time
from typing import Any

from langgraph.graph.state import CompiledStateGraph

from backend.core.agents import build_supervisor
from backend.core.agents.summary_store import get_summary_store, reset_summary_store
from backend.core.data import fetch_ticket_data, format_ticket_data
from backend.core.services.database_service import db_integration_service
from backend.core.services.plan_summarizer import extract_plan_field, summarize_plan

logger = logging.getLogger(__name__)


class HealthSummaryOrchestrator:
    """Orchestrates the end-to-end health summary generation process."""

    def __init__(self):
        """Initialize the orchestrator."""
        self._supervisors: dict[bool, CompiledStateGraph] = {}

    def _get_supervisor(self, for_member: bool = False) -> CompiledStateGraph:
        """Lazy load supervisor agent, cached per for_member flag."""
        if for_member not in self._supervisors:
            logger.info("Building supervisor agent (for_member=%s)...", for_member)
            self._supervisors[for_member] = build_supervisor(for_member=for_member)
        return self._supervisors[for_member]

    def generate_summary(
        self,
        ticket_number: int,
        member_id: str = None,
        event_id: str | None = None,
        force_generate: bool = False,
        for_member: bool = False,
        token_callback=None,
    ) -> dict[str, Any]:
        """
        Generate a health summary for a ticket number.
        Checks database cache first, generates new summary if not found.

        Args:
            ticket_number: Patient ticket number
            member_id: Optional member ID (will be extracted from ticket if not provided)
            event_id: Optional event ID for tracking
            force_generate: Force regeneration of summary
            for_member: Whether this summary is being generated for member view
            token_callback: Optional callback for tracking token usage during generation

        Returns:
            Dict with 'summary' (str), 'cached' (bool), and optionally 'error' (str)
        """
        # Clear summary store for new request
        # NOTE: this is not concurrency-safe if multiple requests share
        # the singleton orchestrator. Consider scoping the store per-request
        # via contextvars if concurrent usage is expected.
        reset_summary_store()
        cached = False
        logger.info("Summary store cleared for new request")

        logger.info("Starting summary generation for ticket %s", ticket_number)
        start_time = time.time()

        # Step 1: Fetch all data to get member_id and check cache
        logger.info("Step 1: Fetching ticket data...")
        raw_data = fetch_ticket_data(ticket_number)

        # Extract member_id from ticket data if not provided.
        # Ticket number is always available, so we fall back to it as a
        # synthetic member_id since downstream DB storage requires one.
        if not member_id:
            member_id = str(raw_data.get("member_id", ""))
            if not member_id:
                logger.warning(
                    "Could not extract member_id from ticket %s, using ticket number as fallback",
                    ticket_number,
                )
                member_id = f"ticket_{ticket_number}"

        logger.info("Processing summary for member_id: %s", member_id)

        # Step 2: Check if summary already exists in database
        logger.info("Step 2: Checking database cache...")

        # Use deterministic serialisation so identical data always produces the same hash
        source_hash = hashlib.sha256(
            json.dumps(raw_data, sort_keys=True, default=str).encode()
        ).hexdigest()

        if not force_generate:
            existing_summary = db_integration_service.summary_service.get_summary(
                member_id, ticket_number, for_member, event_id
            )
            if existing_summary and existing_summary.source_data_hash == source_hash:
                cached = True
                logger.info(
                    "Found cached summary for ticket %s (member: %s)",
                    ticket_number,
                    member_id,
                )
                return {
                    "summary": existing_summary.summary_text,
                    "cached": cached,
                    "summary_id": existing_summary.id,
                }

        logger.info(
            "No cached summary found or data has changed. Generating new summary..."
        )

        # Step 3: Format data into assessment items
        logger.info("Step 3: Formatting assessment items...")
        assessment_items = format_ticket_data(raw_data)

        plan_text = extract_plan_field(assessment_items)
        plan_summary = summarize_plan(plan_text) if plan_text else ""

        # Step 4: Prepare agent input
        logger.info("Step 4: Preparing agent input...")
        agent_input = {
            "role": "user",
            "content": (
                f"Generate a comprehensive clinical summary for ticket {ticket_number}.\n\n"
                f"Assessment Data:\n{json.dumps(assessment_items, ensure_ascii=False)}"
            ),
        }

        # Step 5: Run through supervisor
        logger.info("Step 5: Processing through multi-agent system...")
        supervisor = self._get_supervisor(for_member=for_member)

        # Set run context so worker background threads can read member_id + ticket_number
        store = get_summary_store()
        store.set_run_context(member_id, ticket_number)
        logger.debug("Run context set: member=%s, ticket=%s", member_id, ticket_number)

        final_result = ""
        chunk_count = 0
        for chunk in supervisor.stream({"messages": [agent_input]}):
            chunk_count += 1
            logger.debug("Received chunk %d: %s", chunk_count, list(chunk.keys()))
            logger.debug("Raw chunk data: %s", chunk)

            if "agent" in chunk:
                logger.debug("Agent chunk keys: %s", list(chunk["agent"].keys()))
                if "messages" in chunk["agent"]:
                    messages = chunk["agent"]["messages"]
                    logger.debug("Found %d messages in agent chunk", len(messages))
                    if messages:
                        last_message = messages[-1]
                        logger.debug(
                            "Last message type: %s", type(last_message).__name__
                        )

                        if hasattr(last_message, "content"):
                            content = last_message.content
                            logger.debug("Extracted content length: %d", len(content))
                            if content and not (
                                hasattr(last_message, "tool_calls")
                                and last_message.tool_calls
                            ):
                                final_result = content
                        elif isinstance(last_message, dict):
                            content = last_message.get("content", "")
                            if content:
                                final_result = content

            elif "tools" in chunk:
                logger.debug("Tools chunk - skipping")

            elif "__end__" in chunk:
                logger.debug("Reached end node")

        logger.info(
            "Processed %d chunks. Final result length: %d",
            chunk_count,
            len(final_result),
        )
        if not final_result:
            logger.warning("No content extracted from agent responses")
            return {
                "summary": "",
                "cached": False,
                "error": "No summary content generated",
            }

        logger.info("Summary store used %d references during processing", store.size())

        # Step 6: Store generated summary in database
        processing_time = time.time() - start_time
        logger.info(
            "Step 6: Storing summary in database (processing time: %.2fs)...",
            processing_time,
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
            logger.info("Summary stored in database with ID: %s", stored_summary.id)

            db_integration_service.link_worker_analyses_to_summary(
                member_id=member_id,
                ticket_number=ticket_number,
                summary_id=stored_summary.id,
            )
        except Exception:
            logger.exception("Failed to store summary in database")

        logger.info(
            "Summary generation complete for ticket %s (member: %s)",
            ticket_number,
            member_id,
        )

        # plan_summary is a brief of the previous visit generated by a separate client.
        # It is appended after agent processing intentionally, not passed to agents.
        summary_text = (
            final_result + "\n\n" + plan_summary if plan_summary else final_result
        )
        return {
            "summary": summary_text,
            "cached": cached,
            "summary_id": stored_summary.id if "stored_summary" in locals() else None,
        }


# Singleton instance
_orchestrator = None


def get_orchestrator() -> HealthSummaryOrchestrator:
    """Get the global orchestrator instance."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = HealthSummaryOrchestrator()
    return _orchestrator
