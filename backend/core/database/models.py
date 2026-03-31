"""SQLAlchemy models for the Health Summary System."""

import uuid
from datetime import datetime
from typing import List, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from .base import Base


class Summary(Base):
    """
    Summary model for storing generated health summaries.
    Each summary is linked to a member and ticket.
    """

    __tablename__ = "summaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    member_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    ticket_number: Mapped[int] = mapped_column(Integer, nullable=False, index=True)

    # Summary content
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    summary_type: Mapped[str] = mapped_column(
        String(50), default="health_summary"
    )  # health_summary, follow_up, etc.
    for_member: Mapped[bool] = mapped_column(
        Boolean, default=False
    )  # If summary is tailored for member
    event_id: Mapped[str] = mapped_column(String(100), nullable=False)
    # Processing metadata
    processing_status: Mapped[str] = mapped_column(
        String(50), default="completed"
    )  # queued, processing, completed, failed
    processing_time_seconds: Mapped[Optional[float]] = mapped_column(nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Token usage tracking
    input_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    total_cost: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Source data metadata
    source_data_hash: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True
    )  # Hash of source data for cache validation
    data_sources: Mapped[Optional[dict]] = mapped_column(
        JSON, nullable=True
    )  # List of data sources used

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    chat_conversations: Mapped[List["ChatConversation"]] = relationship(
        "ChatConversation", back_populates="context_summary"
    )
    expert_worker_analyses: Mapped[List["ExpertWorkerAnalysis"]] = relationship(
        "ExpertWorkerAnalysis",
        back_populates="summary",
        cascade="all, delete-orphan",
    )

    # Indexes and constraints
    __table_args__ = (
        UniqueConstraint(
            "member_id", "ticket_number", "for_member", name="uq_member_ticket_summary"
        ),
        Index("ix_summaries_member_created", "member_id", "created_at"),
        Index("ix_summaries_ticket_status", "ticket_number", "processing_status"),
    )

    def __repr__(self):
        return f"<Summary(id={self.id}, member_id='{self.member_id}', ticket={self.ticket_number}, status='{self.processing_status}')>"


class HistoricalAnalysis(Base):
    """
    Historical analysis model for storing trend analysis across multiple tickets.
    """

    __tablename__ = "historical_analyses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    member_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)

    # Analysis content
    overall_analysis: Mapped[str] = mapped_column(Text, nullable=False)
    analysis_type: Mapped[str] = mapped_column(
        String(50), default="comprehensive"
    )  # comprehensive, targeted, etc.
    # Analysis metadata
    tickets_analyzed: Mapped[List[int]] = mapped_column(
        JSON, nullable=False
    )  # List of ticket numbers analyzed
    total_tickets: Mapped[int] = mapped_column(Integer, nullable=False)
    analysis_period_start: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    analysis_period_end: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Processing metadata
    processing_status: Mapped[str] = mapped_column(String(50), default="completed")
    processing_time_seconds: Mapped[Optional[float]] = mapped_column(nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Token usage tracking
    input_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    total_cost: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    assessment_analyses: Mapped[List["AssessmentAnalysis"]] = relationship(
        "AssessmentAnalysis",
        back_populates="historical_analysis",
        cascade="all, delete-orphan",
    )
    chat_conversations: Mapped[List["ChatConversation"]] = relationship(
        "ChatConversation", back_populates="context_historical"
    )

    # Indexes
    __table_args__ = (
        Index("ix_historical_member_created", "member_id", "created_at"),
        Index("ix_historical_status", "processing_status"),
    )

    def __repr__(self):
        return f"<HistoricalAnalysis(id={self.id}, member_id='{self.member_id}', tickets={len(self.tickets_analyzed)})>"


class AssessmentAnalysis(Base):
    """
    Individual assessment analysis model for specific assessment types.
    """

    __tablename__ = "assessment_analyses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    historical_analysis_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("historical_analyses.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Assessment details
    assessment_type: Mapped[str] = mapped_column(
        String(100), nullable=False
    )  # e.g., "blood_work", "vitals", "cpet"
    assessment_name: Mapped[str] = mapped_column(
        String(255), nullable=False
    )  # e.g., "Complete Blood Count"
    analysis_text: Mapped[str] = mapped_column(Text, nullable=False)
    ticket_count: Mapped[int] = mapped_column(
        Integer, nullable=False
    )  # Number of tickets with this assessment

    # Analysis metadata
    key_findings: Mapped[Optional[List[str]]] = mapped_column(
        JSON, nullable=True
    )  # List of key findings
    trend_direction: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True
    )  # improving, declining, stable
    confidence_score: Mapped[Optional[float]] = mapped_column(
        nullable=True
    )  # 0.0 to 1.0

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    historical_analysis: Mapped["HistoricalAnalysis"] = relationship(
        "HistoricalAnalysis", back_populates="assessment_analyses"
    )

    # Indexes
    __table_args__ = (
        Index(
            "ix_assessment_historical_type", "historical_analysis_id", "assessment_type"
        ),
        Index("ix_assessment_type_name", "assessment_type", "assessment_name"),
    )

    def __repr__(self):
        return f"<AssessmentAnalysis(id={self.id}, type='{self.assessment_type}', name='{self.assessment_name}')>"


class ExpertWorkerAnalysis(Base):
    """
    Stores the raw output from each expert worker (wellness, behavior, physical,
    labs, parallel_batch) for a given assessment item.
    Saved immediately when the LLM responds (via background thread) and linked
    to the parent Summary once that record is persisted.
    """

    __tablename__ = "expert_worker_analyses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Parent summary reference — nullable; backfilled after summary is saved
    summary_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("summaries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Run identity — always present so rows are traceable even without a summary
    member_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    ticket_number: Mapped[int] = mapped_column(Integer, nullable=False, index=True)

    # Worker classification
    worker_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # wellness, behavior, physical, labs, parallel_batch
    assessment_type: Mapped[str] = mapped_column(String(100), nullable=False)
    assessment_name: Mapped[str] = mapped_column(String(255), nullable=False)

    # LLM output
    analysis_text: Mapped[str] = mapped_column(Text, nullable=False)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # Relationship
    summary: Mapped[Optional["Summary"]] = relationship(
        "Summary", back_populates="expert_worker_analyses"
    )

    # Indexes
    __table_args__ = (
        Index("ix_ewa_member_ticket", "member_id", "ticket_number"),
        Index("ix_ewa_worker_type", "worker_type", "assessment_type"),
        Index("ix_ewa_summary_id", "summary_id"),
    )

    def __repr__(self):
        return (
            f"<ExpertWorkerAnalysis(id={self.id}, worker='{self.worker_type}', "
            f"name='{self.assessment_name}', summary_id={self.summary_id})>"
        )


class ChatConversation(Base):
    """
    Chat conversation model for storing chat sessions.
    """

    __tablename__ = "chat_conversations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    member_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    vasana_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Conversation metadata
    conversation_title: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True
    )
    context_summary_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("summaries.id", ondelete="SET NULL"), nullable=True
    )
    context_historical_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("historical_analyses.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Session info
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, nullable=False, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    last_message_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    messages: Mapped[List["ChatMessage"]] = relationship(
        "ChatMessage", back_populates="conversation", cascade="all, delete-orphan"
    )
    context_summary: Mapped[Optional["Summary"]] = relationship(
        "Summary", back_populates="chat_conversations"
    )
    context_historical: Mapped[Optional["HistoricalAnalysis"]] = relationship(
        "HistoricalAnalysis", back_populates="chat_conversations"
    )

    # Indexes
    __table_args__ = (
        Index("ix_chat_member_active", "member_id", "is_active"),
        Index("ix_chat_session", "session_id"),
        Index("ix_chat_last_message", "last_message_at"),
    )

    def __repr__(self):
        return f"<ChatConversation(id={self.id}, member_id='{self.member_id}', active={self.is_active})>"


class ChatMessage(Base):
    """
    Individual chat message model.
    """

    __tablename__ = "chat_messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("chat_conversations.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Message content
    role: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # 'user' or 'assistant'
    content: Mapped[str] = mapped_column(Text, nullable=False)
    message_type: Mapped[str] = mapped_column(
        String(50), default="text"
    )  # text, system, error

    # Message metadata
    input_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    processing_time_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    model_used: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # Relationships
    conversation: Mapped["ChatConversation"] = relationship(
        "ChatConversation", back_populates="messages"
    )

    # Indexes
    __table_args__ = (
        Index("ix_message_conversation_created", "conversation_id", "created_at"),
        Index("ix_message_role_type", "role", "message_type"),
    )

    def __repr__(self):
        return f"<ChatMessage(id={self.id}, conversation_id={self.conversation_id}, role='{self.role}')>"
