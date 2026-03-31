"""Database service layer for the Health Summary System."""

import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from backend.core.database import (
    assessment_analysis_repo,
    chat_repo,
    expert_worker_analysis_repo,
    historical_analysis_repo,
    summary_repo,
)
from backend.core.database.models import (
    AssessmentAnalysis,
    ChatConversation,
    ChatMessage,
    ExpertWorkerAnalysis,
    HistoricalAnalysis,
    Summary,
)
from backend.core.utils.hashing import hash_source_data
from backend.core.utils.serialization import serialize_for_json

logger = logging.getLogger(__name__)


class SummaryService:
    """Service for summary-related database operations."""

    def __init__(self):
        self.repo = summary_repo

    def create_summary(
        self,
        member_id: str,
        ticket_number: int,
        summary_text: str,
        source_data: Dict[str, Any] = None,
        processing_time: float = None,
        for_member: bool = False,
        event_id: str = None,
        input_tokens: int = None,
        output_tokens: int = None,
        total_cost: float = None,
    ) -> Summary:
        """Create a new summary (or update if exists)."""
        try:

            # Generate hash of source data for caching
            source_hash = None
            serialized_source_data = None
            if source_data:
                # Serialize datetime objects for JSON storage
                serialized_source_data = serialize_for_json(source_data)
                source_hash = hash_source_data(source_data)

            return self.repo.upsert_summary(
                member_id=member_id,
                ticket_number=ticket_number,
                summary_text=summary_text,
                source_data_hash=source_hash,
                data_sources=serialized_source_data,
                processing_time_seconds=processing_time,
                processing_status="completed",
                for_member=for_member,
                event_id=event_id,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_cost=total_cost,
            )
        except Exception as e:
            logger.error(
                f"Error creating/updating summary for member {member_id}, ticket {ticket_number}: {e}"
            )
            raise

    def get_summary(
        self, member_id: str, ticket_number: int, for_member: bool, event_id: str = None
    ) -> Optional[Summary]:
        """Get a specific summary."""
        try:
            return self.repo.get_by_member_and_ticket(
                member_id, ticket_number, for_member, event_id
            )
        except Exception as e:
            logger.error(
                f"Error getting summary for member {member_id}, ticket {ticket_number}: {e}"
            )
            raise

    def get_member_summaries(self, member_id: str, limit: int = 50) -> List[Summary]:
        """Get all summaries for a member."""
        try:
            return self.repo.get_member_summaries(member_id, limit)
        except Exception as e:
            logger.error(f"Error getting summaries for member {member_id}: {e}")
            raise

    def get_latest_summary(self, member_id: str) -> Optional[Summary]:
        """Get the latest summary for a member."""
        try:
            return self.repo.get_latest_summary(member_id)
        except Exception as e:
            logger.error(f"Error getting latest summary for member {member_id}: {e}")
            raise

    def update_processing_status(
        self, summary_id: int, status: str, error_message: str = None
    ) -> Optional[Summary]:
        """Update the processing status of a summary."""
        try:
            return self.repo.update_processing_status(summary_id, status, error_message)
        except Exception as e:
            logger.error(f"Error updating summary {summary_id} status to {status}: {e}")
            raise


class HistoricalAnalysisService:
    """Service for historical analysis database operations."""

    def __init__(self):
        self.repo = historical_analysis_repo
        self.assessment_repo = assessment_analysis_repo

    def create_analysis(
        self,
        member_id: str,
        overall_analysis: str,
        tickets_analyzed: List[int],
        assessment_analyses: List[Dict[str, Any]] = None,
        processing_time: float = None,
        analysis_period_start: float = None,
        input_tokens: int = None,
        output_tokens: int = None,
        total_cost: float = None,
    ) -> HistoricalAnalysis:
        """Create a new historical analysis with assessment analyses (or replace if exists)."""
        try:

            # Create/replace historical analysis (deletes old ones and creates new)
            analysis = self.repo.upsert_analysis(
                member_id=member_id,
                overall_analysis=overall_analysis,
                tickets_analyzed=tickets_analyzed,
                processing_time_seconds=processing_time,
                processing_status="completed",
                analysis_period_start=analysis_period_start,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_cost=total_cost,
            )

            # Create assessment analyses if provided
            if assessment_analyses:
                for assessment_data in assessment_analyses:
                    self.assessment_repo.create_assessment_analysis(
                        historical_analysis_id=analysis.id,
                        assessment_type=assessment_data.get("assessment_type", ""),
                        assessment_name=assessment_data.get("assessment_name", ""),
                        analysis_text=assessment_data.get("analysis", ""),
                        ticket_count=assessment_data.get("ticket_count", 0),
                        key_findings=assessment_data.get("key_findings"),
                        trend_direction=assessment_data.get("trend_direction"),
                        confidence_score=assessment_data.get("confidence_score"),
                    )

            return analysis
        except Exception as e:
            logger.error(
                f"Error creating/updating historical analysis for member {member_id}: {e}"
            )
            raise

    def get_latest_analysis(self, member_id: str) -> Optional[HistoricalAnalysis]:
        """Get the latest historical analysis for a member."""
        try:
            return self.repo.get_latest_analysis(member_id)
        except Exception as e:
            logger.error(f"Error getting latest analysis for member {member_id}: {e}")
            raise

    def get_member_analyses(
        self, member_id: str, limit: int = 10
    ) -> List[HistoricalAnalysis]:
        """Get historical analyses for a member."""
        try:
            return self.repo.get_member_analyses(member_id, limit)
        except Exception as e:
            logger.error(f"Error getting analyses for member {member_id}: {e}")
            raise

    def get_analysis_with_assessments(
        self, analysis_id: int
    ) -> Tuple[Optional[HistoricalAnalysis], List[AssessmentAnalysis]]:
        """Get a historical analysis with its assessment analyses."""
        try:
            analysis = self.repo.get_by_id(analysis_id)
            assessments = []
            if analysis:
                assessments = self.assessment_repo.get_by_historical_analysis(
                    analysis_id
                )
            return analysis, assessments
        except Exception as e:
            logger.error(f"Error getting analysis {analysis_id} with assessments: {e}")
            raise


class ExpertWorkerAnalysisService:
    """Service for expert worker analysis database operations."""

    def __init__(self):
        self.repo = expert_worker_analysis_repo

    def save_worker_analyses(
        self,
        member_id: str,
        ticket_number: int,
        worker_type: str,
        results: List[Dict[str, Any]],
    ) -> List[ExpertWorkerAnalysis]:
        """
        Bulk-insert rows for a worker's results.
        summary_id is NOT set yet — it will be backfilled later.
        """
        if not results:
            return []
        records = [
            {
                "member_id": member_id,
                "ticket_number": ticket_number,
                "worker_type": worker_type,
                "assessment_type": r.get("assessment_type", ""),
                "assessment_name": r.get("assessment_name", ""),
                "analysis_text": str(r.get("output", "")),
            }
            for r in results
            if isinstance(r, dict) and not r.get("error")
        ]
        try:
            return self.repo.bulk_create(records)
        except Exception as e:
            logger.error(
                f"Error saving worker analyses for {worker_type} "
                f"(member={member_id}, ticket={ticket_number}): {e}"
            )
            return []

    def link_to_summary(
        self, member_id: str, ticket_number: int, summary_id: int
    ) -> int:
        """Backfill summary_id FK for all rows matching member + ticket."""
        try:
            updated = self.repo.link_to_summary(member_id, ticket_number, summary_id)
            logger.info(
                f"Linked {updated} expert worker analyses to summary {summary_id} "
                f"(member={member_id}, ticket={ticket_number})"
            )
            return updated
        except Exception as e:
            logger.error(f"Error linking worker analyses to summary {summary_id}: {e}")
            return 0

    def get_by_summary(self, summary_id: int) -> List[ExpertWorkerAnalysis]:
        """Retrieve all worker analyses linked to a summary."""
        try:
            return self.repo.get_by_summary(summary_id)
        except Exception as e:
            logger.error(
                f"Error retrieving worker analyses for summary {summary_id}: {e}"
            )
            return []


class ChatService:
    """Service for chat-related database operations."""

    def __init__(self):
        self.repo = chat_repo
        from openai import OpenAI

        from backend.config.settings import settings

        self.llm = OpenAI(
            api_key=settings.openai.api_key,
            timeout=settings.openai.timeout,
            max_retries=settings.openai.max_retries,
        )
        self._model = settings.openai.model_supervisor

    def generate_title_if_missing(self, conversation_id: int):
        """Generate a conversation title from user messages if one doesn't exist.

        This is best-effort — failures are logged but never propagated,
        since a missing title should never block the chat response.
        """
        try:
            conversation = self.repo.get_by_id(conversation_id)

            # Already has a title → done
            if conversation.conversation_title:
                return conversation

            # Fetch last few messages (you only need user messages)
            messages = self.repo.get_conversation_messages(conversation_id)
            user_messages = [m.content for m in messages if m.role == "user"]

            # Need minimum 2–3 messages
            if len(user_messages) < 2:
                return conversation

            # --- Generate title from OpenAI ---
            prompt = (
                "Generate a short (3–6 words) meaningful conversation title.\n"
                "Rules:\n"
                "- Do NOT include greetings.\n"
                "- Do NOT reveal filenames.\n"
                "- Do NOT include dates.\n"
                "- Output ONLY the title.\n\n"
                "User messages:\n" + "\n".join(user_messages)
            )

            result = self.llm.chat.completions.create(
                model=self._model,
                messages=[{"role": "user", "content": prompt}],
            )
            title = result.choices[0].message.content.strip()

            # Save title
            self.repo.update(conversation.id, conversation_title=title)
            logger.info(f"Generated title for conversation {conversation_id}: {title}")
            conversation.conversation_title = title
            return conversation

        except Exception:
            logger.exception(
                f"Failed to generate title for conversation {conversation_id} — skipping"
            )
            return None

    def get_or_create_conversation(
        self,
        member_id: str,
        session_id: str = None,
        context_summary_id: int = None,
        context_historical_id: int = None,
    ) -> ChatConversation:
        """Get or create a chat conversation for a member."""
        try:
            conversation = self.repo.get_or_create_conversation(member_id, session_id)

            # Update context if provided
            if context_summary_id or context_historical_id:
                update_data = {}
                if context_summary_id:
                    update_data["context_summary_id"] = context_summary_id
                if context_historical_id:
                    update_data["context_historical_id"] = context_historical_id

                self.repo.update_conversation(conversation.id, **update_data)

            return conversation
        except Exception as e:
            logger.error(
                f"Error getting/creating conversation for member {member_id}: {e}"
            )
            raise

    def update_conversation(
        self,
        conversation_id: str,
        **kwargs,
    ) -> ChatConversation:
        """Update a chat conversation."""
        try:
            return self.repo.update_conversation(conversation_id, **kwargs)
        except Exception as e:
            logger.error(f"Error updating conversation {conversation_id}: {e}")
            raise

    def add_message(
        self,
        conversation_id: int,
        role: str,
        content: str,
        input_tokens: int = None,
        output_tokens: int = None,
        model_used: str = None,
        processing_time_ms: int = None,
    ) -> ChatMessage:
        """Add a message to a conversation."""
        try:
            return self.repo.add_message(
                conversation_id=conversation_id,
                role=role,
                content=content,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                model_used=model_used,
                processing_time_ms=processing_time_ms,
            )
        except Exception as e:
            logger.error(f"Error adding message to conversation {conversation_id}: {e}")
            raise

    def get_conversation_history(
        self, conversation_id: int, limit: int = 100
    ) -> List[ChatMessage]:
        """Get conversation message history."""
        try:
            return self.repo.get_conversation_messages(conversation_id, limit)
        except Exception as e:
            logger.error(f"Error getting conversation {conversation_id} history: {e}")
            raise

    def get_member_conversations(
        self, member_id: str, active_only: bool = True, limit: int = 50
    ) -> List[ChatConversation]:
        """Get conversations for a member."""
        try:
            return self.repo.get_member_conversations(member_id, active_only, limit)
        except Exception as e:
            logger.error(f"Error getting conversations for member {member_id}: {e}")
            raise


class DatabaseIntegrationService:
    """Main service that integrates all database operations."""

    def __init__(self):
        self.summary_service = SummaryService()
        self.historical_service = HistoricalAnalysisService()
        self.chat_service = ChatService()
        self.expert_worker_service = ExpertWorkerAnalysisService()

    def store_summary_result(
        self,
        member_id: str,
        ticket_number: int,
        summary_text: str,
        source_data: Dict[str, Any] = None,
        processing_time: float = None,
        for_member: bool = False,
        event_id: str = None,
        input_tokens: int = None,
        output_tokens: int = None,
        total_cost: float = None,
    ) -> Summary:
        """Store a generated summary in the database."""
        start_time = time.time()
        try:
            summary = self.summary_service.create_summary(
                member_id=member_id,
                ticket_number=ticket_number,
                summary_text=summary_text,
                source_data=source_data,
                processing_time=processing_time,
                for_member=for_member,
                event_id=event_id,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_cost=total_cost,
            )

            storage_time = time.time() - start_time
            logger.info(
                f"Stored summary for member {member_id}, ticket {ticket_number} in {storage_time:.2f}s"
            )
            return summary

        except Exception as e:
            logger.error(
                f"Failed to store summary for member {member_id}, ticket {ticket_number}: {e}"
            )
            raise

    def store_historical_analysis_result(
        self,
        member_id: str,
        overall_analysis: str,
        tickets_analyzed: List[int],
        assessment_analyses: List[Dict[str, Any]] = None,
        processing_time: float = None,
        analysis_period_start: float = None,
        input_tokens: int = None,
        output_tokens: int = None,
        total_cost: float = None,
    ) -> HistoricalAnalysis:
        """Store a generated historical analysis in the database."""
        start_time = time.time()
        try:
            analysis = self.historical_service.create_analysis(
                member_id=member_id,
                overall_analysis=overall_analysis,
                tickets_analyzed=tickets_analyzed,
                assessment_analyses=assessment_analyses,
                processing_time=processing_time,
                analysis_period_start=analysis_period_start,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_cost=total_cost,
            )

            storage_time = time.time() - start_time
            logger.info(
                f"Stored historical analysis for member {member_id} ({len(tickets_analyzed)} tickets) in {storage_time:.2f}s"
            )
            return analysis

        except Exception as e:
            logger.error(
                f"Failed to store historical analysis for member {member_id}: {e}"
            )
            raise

    def save_worker_analyses(
        self,
        member_id: str,
        ticket_number: int,
        worker_type: str,
        results: List[Dict[str, Any]],
    ) -> None:
        """Save expert worker analysis results immediately (called from worker background threads)."""
        try:
            saved = self.expert_worker_service.save_worker_analyses(
                member_id=member_id,
                ticket_number=ticket_number,
                worker_type=worker_type,
                results=results,
            )
            logger.info(
                f"✅ Saved {len(saved)} {worker_type} analyses "
                f"(member={member_id}, ticket={ticket_number})"
            )
        except Exception as e:
            logger.error(f"Failed to save {worker_type} worker analyses: {e}")

    def link_worker_analyses_to_summary(
        self, member_id: str, ticket_number: int, summary_id: int
    ) -> None:
        """Backfill summary_id on all expert worker analyses for this member+ticket."""
        try:
            self.expert_worker_service.link_to_summary(
                member_id, ticket_number, summary_id
            )
        except Exception as e:
            logger.error(f"Failed to link worker analyses to summary {summary_id}: {e}")


# Global service instance
db_integration_service = DatabaseIntegrationService()
