"""Repository classes for database operations."""

import logging
from datetime import datetime, timezone
from typing import Any, List, Optional

from sqlalchemy import and_, desc

from .cache_session import get_cache_db_session_context
from .models import (
    AssessmentAnalysis,
    ChatConversation,
    ChatMessage,
    ExpertWorkerAnalysis,
    HistoricalAnalysis,
    Summary,
)

logger = logging.getLogger(__name__)


def detach_from_session(db, obj):
    """Helper function to detach objects from session."""
    if obj is None:
        return obj
    elif isinstance(obj, list):
        for item in obj:
            if item:
                db.expunge(item)
        return obj
    else:
        db.expunge(obj)
        return obj


class BaseRepository:
    """Base repository class with common operations."""

    def __init__(self, model_class):
        self.model_class = model_class

    def get_by_id(self, id: int) -> Optional[Any]:
        """Get a record by ID."""
        with get_cache_db_session_context() as db:
            instance = (
                db.query(self.model_class).filter(self.model_class.id == id).first()
            )
            return detach_from_session(db, instance)

    def create(self, **kwargs) -> Any:
        """Create a new record."""
        with get_cache_db_session_context() as db:
            instance = self.model_class(**kwargs)
            db.add(instance)
            db.flush()  # Get the ID
            db.refresh(instance)
            return detach_from_session(db, instance)

    def update(self, id: int, **kwargs) -> Optional[Any]:
        """Update a record by ID."""
        with get_cache_db_session_context() as db:
            instance = (
                db.query(self.model_class).filter(self.model_class.id == id).first()
            )
            if instance:
                for key, value in kwargs.items():
                    setattr(instance, key, value)
                instance.updated_at = datetime.now(timezone.utc)
                db.flush()
                db.refresh(instance)
            return detach_from_session(db, instance)

    def delete(self, id: int) -> bool:
        """Delete a record by ID."""
        with get_cache_db_session_context() as db:
            instance = (
                db.query(self.model_class).filter(self.model_class.id == id).first()
            )
            if instance:
                db.delete(instance)
                return True
            return False


class SummaryRepository(BaseRepository):
    """Repository for Summary operations."""

    def __init__(self):
        super().__init__(Summary)

    def get_by_member_and_ticket(
        self, member_id: str, ticket_number: int, for_member: bool, event_id: str
    ) -> Optional[Summary]:
        """Get summary by member_id and ticket_number."""
        with get_cache_db_session_context() as db:
            query = db.query(Summary).filter(
                and_(
                    Summary.member_id == member_id,
                    Summary.ticket_number == ticket_number,
                    Summary.for_member == for_member,
                )
            )
            instance = (
                query.filter(Summary.event_id == event_id).first()
                if event_id
                else query.first()
            )
            return detach_from_session(db, instance)

    def get_member_summaries(self, member_id: str, limit: int = 50) -> List[Summary]:
        """Get all summaries for a member, ordered by creation date (newest first)."""
        with get_cache_db_session_context() as db:
            instances = (
                db.query(Summary)
                .filter(Summary.member_id == member_id)
                .order_by(desc(Summary.created_at))
                .limit(limit)
                .all()
            )
            return detach_from_session(db, instances)

    def get_latest_summary(self, member_id: str) -> Optional[Summary]:
        """Get the latest summary for a member."""
        with get_cache_db_session_context() as db:
            instance = (
                db.query(Summary)
                .filter(Summary.member_id == member_id, Summary.for_member == False)
                .order_by(desc(Summary.created_at))
                .first()
            )
            return detach_from_session(db, instance)

    def create_summary(
        self, member_id: str, ticket_number: int, summary_text: str, **kwargs
    ) -> Summary:
        """Create a new summary."""
        summary_data = {
            "member_id": member_id,
            "ticket_number": ticket_number,
            "summary_text": summary_text,
            **kwargs,
        }
        return self.create(**summary_data)

    def update_processing_status(
        self,
        id: int,
        status: str,
        error_message: str = None,
        processing_time: float = None,
    ) -> Optional[Summary]:
        """Update processing status of a summary."""
        update_data = {"processing_status": status}
        if error_message:
            update_data["error_message"] = error_message
        if processing_time:
            update_data["processing_time_seconds"] = processing_time

        return self.update(id, **update_data)

    def get_summaries_by_status(self, status: str, limit: int = 100) -> List[Summary]:
        """Get summaries by processing status."""
        with get_cache_db_session_context() as db:
            instances = (
                db.query(Summary)
                .filter(Summary.processing_status == status)
                .order_by(Summary.created_at)
                .limit(limit)
                .all()
            )
            return detach_from_session(db, instances)

    def upsert_summary(
        self, member_id: str, ticket_number: int, summary_text: str, **kwargs
    ) -> Summary:
        """Update existing summary or create new one (upsert operation)."""
        with get_cache_db_session_context() as db:
            # Check if summary already exists
            existing = (
                db.query(Summary)
                .filter(
                    and_(
                        Summary.member_id == member_id,
                        Summary.ticket_number == ticket_number,
                        Summary.for_member == kwargs.get("for_member", False),
                    )
                )
                .first()
            )

            if existing:
                # Update existing summary
                existing.summary_text = summary_text
                existing.updated_at = datetime.now(timezone.utc)

                # Update other fields if provided
                for key, value in kwargs.items():
                    if hasattr(existing, key):
                        setattr(existing, key, value)

                db.flush()
                db.refresh(existing)
                return detach_from_session(db, existing)
            else:
                # Create new summary
                summary_data = {
                    "member_id": member_id,
                    "ticket_number": ticket_number,
                    "summary_text": summary_text,
                    **kwargs,
                }
                instance = Summary(**summary_data)
                db.add(instance)
                db.flush()
                db.refresh(instance)
                return detach_from_session(db, instance)


class HistoricalAnalysisRepository(BaseRepository):
    """Repository for HistoricalAnalysis operations."""

    def __init__(self):
        super().__init__(HistoricalAnalysis)

    def get_member_analyses(
        self, member_id: str, limit: int = 10
    ) -> List[HistoricalAnalysis]:
        """Get historical analyses for a member."""
        with get_cache_db_session_context() as db:
            instances = (
                db.query(HistoricalAnalysis)
                .filter(HistoricalAnalysis.member_id == member_id)
                .order_by(desc(HistoricalAnalysis.created_at))
                .limit(limit)
                .all()
            )
            return detach_from_session(db, instances)

    def get_latest_analysis(
        self, member_id: str, event_id: Optional[str] = None
    ) -> Optional[HistoricalAnalysis]:
        """Get the latest historical analysis for a member."""
        with get_cache_db_session_context() as db:
            query = db.query(HistoricalAnalysis).filter(
                HistoricalAnalysis.member_id == member_id
            )

            if event_id:
                query = query.filter(HistoricalAnalysis.event_id == event_id)

            instance = query.order_by(desc(HistoricalAnalysis.created_at)).first()
            return detach_from_session(db, instance)

    def create_analysis(
        self,
        member_id: str,
        overall_analysis: str,
        tickets_analyzed: List[int],
        **kwargs
    ) -> HistoricalAnalysis:
        """Create a new historical analysis."""
        analysis_data = {
            "member_id": member_id,
            "overall_analysis": overall_analysis,
            "tickets_analyzed": tickets_analyzed,
            "total_tickets": len(tickets_analyzed),
            **kwargs,
        }
        return self.create(**analysis_data)

    def get_analyses_by_status(
        self, status: str, limit: int = 100
    ) -> List[HistoricalAnalysis]:
        """Get analyses by processing status."""
        with get_cache_db_session_context() as db:
            instances = (
                db.query(HistoricalAnalysis)
                .filter(HistoricalAnalysis.processing_status == status)
                .order_by(HistoricalAnalysis.created_at)
                .limit(limit)
                .all()
            )
            return detach_from_session(db, instances)

    def delete_member_analyses(self, member_id: str) -> int:
        """Delete all historical analyses for a member (cascade deletes assessment analyses)."""
        with get_cache_db_session_context() as db:
            deleted_count = (
                db.query(HistoricalAnalysis)
                .filter(HistoricalAnalysis.member_id == member_id)
                .delete()
            )
            db.flush()
            return deleted_count

    def upsert_analysis(
        self,
        member_id: str,
        overall_analysis: str,
        tickets_analyzed: List[int],
        **kwargs
    ) -> HistoricalAnalysis:
        """Delete existing analyses and create new one (upsert operation for historical analysis)."""
        with get_cache_db_session_context() as db:
            # Delete all existing analyses for this member
            # This cascades to delete related assessment_analyses
            db.query(HistoricalAnalysis).filter(
                HistoricalAnalysis.member_id == member_id,
            ).delete()

            # Create new analysis
            analysis_data = {
                "member_id": member_id,
                "overall_analysis": overall_analysis,
                "tickets_analyzed": tickets_analyzed,
                "total_tickets": len(tickets_analyzed),
                **kwargs,
            }
            instance = HistoricalAnalysis(**analysis_data)
            db.add(instance)
            db.flush()
            db.refresh(instance)
            return detach_from_session(db, instance)


class AssessmentAnalysisRepository(BaseRepository):
    """Repository for AssessmentAnalysis operations."""

    def __init__(self):
        super().__init__(AssessmentAnalysis)

    def get_by_historical_analysis(
        self, historical_analysis_id: int
    ) -> List[AssessmentAnalysis]:
        """Get assessment analyses for a historical analysis."""
        with get_cache_db_session_context() as db:
            instances = (
                db.query(AssessmentAnalysis)
                .filter(
                    AssessmentAnalysis.historical_analysis_id == historical_analysis_id
                )
                .order_by(
                    AssessmentAnalysis.assessment_type,
                    AssessmentAnalysis.assessment_name,
                )
                .all()
            )
            return detach_from_session(db, instances)

    def create_assessment_analysis(
        self,
        historical_analysis_id: int,
        assessment_type: str,
        assessment_name: str,
        analysis_text: str,
        ticket_count: int,
        **kwargs
    ) -> AssessmentAnalysis:
        """Create a new assessment analysis."""
        analysis_data = {
            "historical_analysis_id": historical_analysis_id,
            "assessment_type": assessment_type,
            "assessment_name": assessment_name,
            "analysis_text": analysis_text,
            "ticket_count": ticket_count,
            **kwargs,
        }
        return self.create(**analysis_data)

    def get_by_assessment_type(
        self, assessment_type: str, limit: int = 100
    ) -> List[AssessmentAnalysis]:
        """Get assessment analyses by type."""
        with get_cache_db_session_context() as db:
            instances = (
                db.query(AssessmentAnalysis)
                .filter(AssessmentAnalysis.assessment_type == assessment_type)
                .order_by(desc(AssessmentAnalysis.created_at))
                .limit(limit)
                .all()
            )
            return detach_from_session(db, instances)


class ChatRepository(BaseRepository):
    """Repository for Chat operations."""

    def __init__(self):
        super().__init__(ChatConversation)

    def get_member_conversations(
        self, member_id: str, active_only: bool = True, limit: int = 50
    ) -> List[ChatConversation]:
        """Get conversations for a member."""
        with get_cache_db_session_context() as db:
            query = db.query(ChatConversation).filter(
                ChatConversation.member_id == member_id
            )
            if active_only:
                query = query.filter(ChatConversation.is_active)
            instances = (
                query.order_by(desc(ChatConversation.last_message_at))
                .limit(limit)
                .all()
            )
            return detach_from_session(db, instances)

    def create_conversation(self, member_id: str, **kwargs) -> ChatConversation:
        """Create a new chat conversation."""
        conversation_data = {"member_id": member_id, **kwargs}
        return self.create(**conversation_data)

    def update_conversation(self, conversation_id: str, **kwargs):
        """Update a chat conversation."""
        return super().update(conversation_id, **kwargs)

    def get_conversation_messages(
        self, conversation_id: int, limit: int = 100
    ) -> List[ChatMessage]:
        """Get messages for a conversation."""
        with get_cache_db_session_context() as db:
            instances = (
                db.query(ChatMessage)
                .filter(ChatMessage.conversation_id == conversation_id)
                .order_by(ChatMessage.created_at)
                .limit(limit)
                .all()
            )
            return detach_from_session(db, instances)

    def add_message(
        self, conversation_id: int, role: str, content: str, **kwargs
    ) -> ChatMessage:
        """Add a message to a conversation."""
        with get_cache_db_session_context() as db:
            message_data = {
                "conversation_id": conversation_id,
                "role": role,
                "content": content,
                **kwargs,
            }
            message = ChatMessage(**message_data)
            db.add(message)

            # Update conversation's last_message_at
            conversation = (
                db.query(ChatConversation)
                .filter(ChatConversation.id == conversation_id)
                .first()
            )
            if conversation:
                conversation.last_message_at = datetime.now()

            db.flush()
            db.refresh(message)
            return detach_from_session(db, message)

    def get_or_create_conversation(
        self, member_id: str, session_id: str = None
    ) -> ChatConversation:
        """Get existing active conversation or create a new one."""
        with get_cache_db_session_context() as db:
            # Try to find an active conversation
            conversation = (
                db.query(ChatConversation)
                .filter(
                    and_(
                        ChatConversation.member_id == member_id,
                        ChatConversation.session_id == session_id,
                        ChatConversation.is_active,
                    )
                )
                .order_by(desc(ChatConversation.last_message_at))
                .first()
            )

            if not conversation:
                # Create new conversation
                conversation = ChatConversation(
                    member_id=member_id, session_id=session_id, is_active=True
                )
                db.add(conversation)
                db.flush()
                db.refresh(conversation)

            return detach_from_session(db, conversation)


class ExpertWorkerAnalysisRepository(BaseRepository):
    """Repository for ExpertWorkerAnalysis operations."""

    def __init__(self):
        super().__init__(ExpertWorkerAnalysis)

    def bulk_create(self, records: List[dict]) -> List[ExpertWorkerAnalysis]:
        """Batch-insert multiple expert worker analysis rows."""
        if not records:
            return []
        with get_cache_db_session_context() as db:
            instances = [ExpertWorkerAnalysis(**r) for r in records]
            db.add_all(instances)
            db.flush()
            for inst in instances:
                db.refresh(inst)
            return detach_from_session(db, instances)

    def link_to_summary(
        self, member_id: str, ticket_number: int, summary_id: int
    ) -> int:
        """
        Backfill summary_id for all rows matching member_id + ticket_number.
        Returns the count of updated rows.
        """
        with get_cache_db_session_context() as db:
            updated = (
                db.query(ExpertWorkerAnalysis)
                .filter(
                    and_(
                        ExpertWorkerAnalysis.member_id == member_id,
                        ExpertWorkerAnalysis.ticket_number == ticket_number,
                        ExpertWorkerAnalysis.summary_id.is_(None),
                    )
                )
                .update({"summary_id": summary_id}, synchronize_session=False)
            )
            db.flush()
            return updated

    def get_by_summary(self, summary_id: int) -> List[ExpertWorkerAnalysis]:
        """Get latest batch of expert worker analyses for a given summary."""
        with get_cache_db_session_context() as db:

            # Step 1: Get latest record
            latest = (
                db.query(ExpertWorkerAnalysis)
                .filter(ExpertWorkerAnalysis.summary_id == summary_id)
                .order_by(desc(ExpertWorkerAnalysis.created_at))
                .first()
            )

            if not latest:
                return []

            from datetime import timedelta

            # Step 2: Fetch all analyses in same time window
            instances = (
                db.query(ExpertWorkerAnalysis)
                .filter(
                    ExpertWorkerAnalysis.summary_id == summary_id,
                    ExpertWorkerAnalysis.created_at
                    >= latest.created_at - timedelta(seconds=2),
                    ExpertWorkerAnalysis.created_at
                    <= latest.created_at + timedelta(seconds=2),
                )
                .order_by(
                    ExpertWorkerAnalysis.worker_type,
                    ExpertWorkerAnalysis.assessment_name,
                )
                .all()
            )

            return detach_from_session(db, instances)

    def get_by_member_ticket(self, member_id: str, ticket_number: int):
        """Get all expert worker analyses for a given member_id and ticket_number."""
        with get_cache_db_session_context() as db:

            latest = (
                db.query(ExpertWorkerAnalysis)
                .filter(
                    ExpertWorkerAnalysis.member_id == member_id,
                    ExpertWorkerAnalysis.ticket_number == ticket_number,
                )
                .order_by(desc(ExpertWorkerAnalysis.created_at))
                .first()
            )

            if not latest:
                return []

            from datetime import timedelta

            instances = (
                db.query(ExpertWorkerAnalysis)
                .filter(
                    ExpertWorkerAnalysis.member_id == member_id,
                    ExpertWorkerAnalysis.ticket_number == ticket_number,
                    ExpertWorkerAnalysis.created_at
                    >= latest.created_at - timedelta(seconds=2),
                    ExpertWorkerAnalysis.created_at
                    <= latest.created_at + timedelta(seconds=2),
                )
                .order_by(desc(ExpertWorkerAnalysis.created_at))
                .all()
            )

            return detach_from_session(db, instances)

    def get_by_id(self, analysis_id: int) -> ExpertWorkerAnalysis | None:
        """Fetch a single expert worker analysis by primary key."""
        with get_cache_db_session_context() as db:
            instance = (
                db.query(ExpertWorkerAnalysis)
                .filter(ExpertWorkerAnalysis.id == analysis_id)
                .first()
            )
            if instance:
                return detach_from_session(db, [instance])[0]
            return None


# Repository instances
summary_repo = SummaryRepository()
historical_analysis_repo = HistoricalAnalysisRepository()
assessment_analysis_repo = AssessmentAnalysisRepository()
chat_repo = ChatRepository()
expert_worker_analysis_repo = ExpertWorkerAnalysisRepository()
