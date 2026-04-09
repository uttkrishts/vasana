"""Main orchestration logic for the health summary system."""

import json
import logging
import time
from functools import lru_cache
from typing import Optional

from langgraph.graph.state import CompiledStateGraph

from backend.api.schema.summary import SummaryResult
from backend.core.agents import build_supervisor
from backend.core.agents.summary_store import get_summary_store, reset_summary_store
from backend.core.data import fetch_ticket_data, format_ticket_data
from backend.core.services.database_service import db_integration_service
from backend.core.services.plan_summarizer import extract_plan_field, summarize_plan
from backend.core.utils.hashing import hash_source_data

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

    def _extract_content_from_chunk(self, chunk: dict) -> Optional[str]:
        """
        Extract content from agent response chunk.
        """
        # Handle agent chunks
        agent_data = chunk.get("agent")
        if not agent_data:
            return None

        messages = agent_data.get("messages", [])
        if not messages:
            return None

        last_message = messages[-1]

        # Skip tool calls - they're not final content
        if hasattr(last_message, "tool_calls") and last_message.tool_calls:
            return None

        # Extract content from message object
        if hasattr(last_message, "content"):
            content = last_message.content
            return content if content else None

        # Extract content from dict representation
        if isinstance(last_message, dict):
            content = last_message.get("content", "")
            return content if content else None

        return None

    def generate_summary(
        self,
        ticket_number: int,
        member_id: Optional[str] = None,
        event_id: Optional[str] = None,
        force_generate: bool = False,
        for_member: bool = False,
        token_callback=None,
    ) -> SummaryResult:
        """
        Generate a health summary for a ticket number.

        Process flow:
        1. Fetch ticket data and extract member_id
        2. Check database cache (unless force_generate=True)
        3. If not cached, format data and generate via supervisor
        4. Store result in database
        5. Return SummaryResult object

        Args:
            ticket_number: Patient ticket number
            member_id: Optional member ID (extracted from ticket if not provided)
            event_id: Optional event ID for tracking
            force_generate: Force regeneration, skip cache check
            for_member: Whether this summary is for member view
            token_callback: Optional callback for tracking token usage

        Returns:
            SummaryResult: Structured result with summary, cache status, and errors

        Note:
            - Clears summary store at start (not thread-safe if orchestrator shared)
            - DB storage failures are logged but don't prevent returning summary
            - Plan summary is appended after generation (not passed to agents)
        """
        reset_summary_store()
        stored_summary = None
        source_hash = None  # Will be computed only when needed

        logger.info("Summary store cleared for new request")
        logger.info("Starting summary generation for ticket %s", ticket_number)
        start_time = time.time()

        # STEP 1: Fetch ticket data
        logger.info("Step 1: Fetching ticket data...")
        raw_data = fetch_ticket_data(ticket_number)

        # Extract member_id from ticket data if not provided
        if not member_id:
            member_id = str(raw_data.get("member_id", ""))
            if not member_id:
                logger.warning(
                    "Could not extract member_id from ticket %s, using ticket number as fallback",
                    ticket_number,
                )
                member_id = f"ticket_{ticket_number}"

        logger.info("Processing summary for member_id: %s", member_id)

        # STEP 2: Check database cache
        logger.info("Step 2: Checking database cache...")

        if not force_generate:
            source_hash = hash_source_data(raw_data)
            existing_summary = db_integration_service.summary_service.get_summary(
                member_id, ticket_number, for_member, event_id
            )

            if existing_summary and existing_summary.source_data_hash == source_hash:
                logger.info(
                    "Found cached summary for ticket %s (member: %s)",
                    ticket_number,
                    member_id,
                )
                return SummaryResult(
                    summary=existing_summary.summary_text,
                    cached=True,
                    summary_id=existing_summary.id,
                )

        logger.info(
            "No cached summary found or data has changed. Generating new summary..."
        )

        # STEP 3: Format assessment data
        logger.info("Step 3: Formatting assessment items...")
        assessment_items = format_ticket_data(raw_data)

        # Extract and summarize plan (done separately, appended later)
        plan_text = extract_plan_field(assessment_items)
        plan_summary = summarize_plan(plan_text) if plan_text else ""

        # STEP 4: Prepare agent input
        logger.info("Step 4: Preparing agent input...")
        agent_input = {
            "role": "user",
            "content": (
                f"Generate a comprehensive clinical summary for ticket {ticket_number}.\n\n"
                f"Assessment Data:\n{json.dumps(assessment_items, ensure_ascii=False)}"
            ),
        }

        # STEP 5: Run through supervisor
        logger.info("Step 5: Processing through multi-agent system...")
        supervisor = self._get_supervisor(for_member=for_member)

        # Set run context for worker threads
        store = get_summary_store()
        store.set_run_context(member_id, ticket_number)
        logger.debug("Run context set: member=%s, ticket=%s", member_id, ticket_number)

        final_result = ""
        chunk_count = 0

        for chunk in supervisor.stream({"messages": [agent_input]}):
            chunk_count += 1

            if logger.isEnabledFor(logging.DEBUG):
                logger.debug("Received chunk %d: %s", chunk_count, list(chunk.keys()))
                logger.debug("Raw chunk data: %s", chunk)

            # Skip end markers and tool chunks
            if "__end__" in chunk:
                if logger.isEnabledFor(logging.DEBUG):
                    logger.debug("Reached end node")
                continue

            if "tools" in chunk:
                if logger.isEnabledFor(logging.DEBUG):
                    logger.debug("Tools chunk - skipping")
                continue

            # Extract content using helper method
            content = self._extract_content_from_chunk(chunk)
            if content:
                final_result = content
                if logger.isEnabledFor(logging.DEBUG):
                    logger.debug("Extracted content length: %d", len(content))

        logger.info(
            "Processed %d chunks. Final result length: %d",
            chunk_count,
            len(final_result),
        )
        if not final_result:
            logger.warning("No content extracted from agent responses")

        logger.info("Summary store used %d references during processing", store.size())

        # STEP 6: Store in database
        processing_time = time.time() - start_time
        logger.info(
            "Step 6: Storing summary in database (processing time: %.2fs)...",
            processing_time,
        )

        if source_hash is None:  # Only if we didn't compute it earlier
            source_hash = hash_source_data(raw_data)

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

            # Link worker analyses to this summary
            db_integration_service.link_worker_analyses_to_summary(
                member_id=member_id,
                ticket_number=ticket_number,
                summary_id=stored_summary.id,
            )
        except Exception as e:
            logger.exception("Failed to store summary in database")

        logger.info(
            "Summary generation complete for ticket %s (member: %s)",
            ticket_number,
            member_id,
        )

        summary_parts = [final_result] if final_result else []
        if plan_summary:
            summary_parts.append(plan_summary)
        summary_text = "\n\n".join(summary_parts)

        return SummaryResult(
            summary=summary_text,
            cached=False,
            summary_id=stored_summary.id if stored_summary else None,
        )


@lru_cache(maxsize=1)
def get_orchestrator() -> HealthSummaryOrchestrator:
    """
    Get the global orchestrator instance.
    Uses LRU cache to ensure singleton pattern - only one instance created.

    Returns:
        HealthSummaryOrchestrator: Global orchestrator instance
    """
    return HealthSummaryOrchestrator()
