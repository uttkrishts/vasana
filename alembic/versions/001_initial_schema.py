"""Initial cache database schema

Revision ID: 001_initial
Revises: 
Create Date: 2025-11-24 15:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '001_initial'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create initial cache database schema."""
    
    # Create summaries table
    op.create_table(
        'summaries',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('member_id', sa.String(length=100), nullable=False),
        sa.Column('ticket_number', sa.Integer(), nullable=False),
        sa.Column('summary_text', sa.Text(), nullable=False),
        sa.Column('summary_type', sa.String(length=50), nullable=False, server_default='health_summary'),
        sa.Column('processing_status', sa.String(length=50), nullable=False, server_default='completed'),
        sa.Column('processing_time_seconds', sa.Float(), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('source_data_hash', sa.String(length=64), nullable=True),
        sa.Column('data_sources', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_summaries'),
        sa.UniqueConstraint('member_id', 'ticket_number', name='uq_member_ticket_summary')
    )
    op.create_index('ix_summaries_member_created', 'summaries', ['member_id', 'created_at'])
    op.create_index('ix_summaries_member_id', 'summaries', ['member_id'])
    op.create_index('ix_summaries_ticket_number', 'summaries', ['ticket_number'])
    op.create_index('ix_summaries_ticket_status', 'summaries', ['ticket_number', 'processing_status'])
    
    # Create historical_analyses table
    op.create_table(
        'historical_analyses',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('member_id', sa.String(length=100), nullable=False),
        sa.Column('overall_analysis', sa.Text(), nullable=False),
        sa.Column('analysis_type', sa.String(length=50), nullable=False, server_default='comprehensive'),
        sa.Column('tickets_analyzed', sa.JSON(), nullable=False),
        sa.Column('total_tickets', sa.Integer(), nullable=False),
        sa.Column('analysis_period_start', sa.DateTime(timezone=True), nullable=True),
        sa.Column('analysis_period_end', sa.DateTime(timezone=True), nullable=True),
        sa.Column('processing_status', sa.String(length=50), nullable=False, server_default='completed'),
        sa.Column('processing_time_seconds', sa.Float(), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id', name='pk_historical_analyses')
    )
    op.create_index('ix_historical_analyses_member_id', 'historical_analyses', ['member_id'])
    op.create_index('ix_historical_member_created', 'historical_analyses', ['member_id', 'created_at'])
    op.create_index('ix_historical_status', 'historical_analyses', ['processing_status'])
    
    # Create chat_conversations table
    op.create_table(
        'chat_conversations',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('member_id', sa.String(length=100), nullable=False),
        sa.Column('conversation_title', sa.String(length=255), nullable=True),
        sa.Column('context_summary_id', sa.Integer(), nullable=True),
        sa.Column('context_historical_id', sa.Integer(), nullable=True),
        sa.Column('session_id', sa.String(length=100), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('last_message_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['context_historical_id'], ['historical_analyses.id'], 
                                name='fk_chat_conversations_context_historical_id_historical_analyses'),
        sa.ForeignKeyConstraint(['context_summary_id'], ['summaries.id'], 
                                name='fk_chat_conversations_context_summary_id_summaries'),
        sa.PrimaryKeyConstraint('id', name='pk_chat_conversations')
    )
    op.create_index('ix_chat_conversations_member_id', 'chat_conversations', ['member_id'])
    op.create_index('ix_chat_last_message', 'chat_conversations', ['last_message_at'])
    op.create_index('ix_chat_member_active', 'chat_conversations', ['member_id', 'is_active'])
    op.create_index('ix_chat_session', 'chat_conversations', ['session_id'])
    
    # Create assessment_analyses table
    op.create_table(
        'assessment_analyses',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('historical_analysis_id', sa.Integer(), nullable=False),
        sa.Column('assessment_type', sa.String(length=100), nullable=False),
        sa.Column('assessment_name', sa.String(length=255), nullable=False),
        sa.Column('analysis_text', sa.Text(), nullable=False),
        sa.Column('ticket_count', sa.Integer(), nullable=False),
        sa.Column('key_findings', sa.JSON(), nullable=True),
        sa.Column('trend_direction', sa.String(length=50), nullable=True),
        sa.Column('confidence_score', sa.Float(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['historical_analysis_id'], ['historical_analyses.id'], 
                                name='fk_assessment_analyses_historical_analysis_id_historical_analyses'),
        sa.PrimaryKeyConstraint('id', name='pk_assessment_analyses')
    )
    op.create_index('ix_assessment_analyses_historical_analysis_id', 'assessment_analyses', ['historical_analysis_id'])
    op.create_index('ix_assessment_historical_type', 'assessment_analyses', ['historical_analysis_id', 'assessment_type'])
    op.create_index('ix_assessment_type_name', 'assessment_analyses', ['assessment_type', 'assessment_name'])
    
    # Create chat_messages table
    op.create_table(
        'chat_messages',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('conversation_id', sa.Integer(), nullable=False),
        sa.Column('role', sa.String(length=20), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('message_type', sa.String(length=50), nullable=False, server_default='text'),
        sa.Column('token_count', sa.Integer(), nullable=True),
        sa.Column('processing_time_ms', sa.Integer(), nullable=True),
        sa.Column('model_used', sa.String(length=100), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['conversation_id'], ['chat_conversations.id'], 
                                name='fk_chat_messages_conversation_id_chat_conversations'),
        sa.PrimaryKeyConstraint('id', name='pk_chat_messages')
    )
    op.create_index('ix_chat_messages_conversation_id', 'chat_messages', ['conversation_id'])
    op.create_index('ix_message_conversation_created', 'chat_messages', ['conversation_id', 'created_at'])
    op.create_index('ix_message_role_type', 'chat_messages', ['role', 'message_type'])


def downgrade() -> None:
    """Drop all cache database tables."""
    
    # Drop tables in reverse order (handle foreign key dependencies)
    op.drop_index('ix_message_role_type', table_name='chat_messages')
    op.drop_index('ix_message_conversation_created', table_name='chat_messages')
    op.drop_index('ix_chat_messages_conversation_id', table_name='chat_messages')
    op.drop_table('chat_messages')
    
    op.drop_index('ix_assessment_type_name', table_name='assessment_analyses')
    op.drop_index('ix_assessment_historical_type', table_name='assessment_analyses')
    op.drop_index('ix_assessment_analyses_historical_analysis_id', table_name='assessment_analyses')
    op.drop_table('assessment_analyses')
    
    op.drop_index('ix_chat_session', table_name='chat_conversations')
    op.drop_index('ix_chat_member_active', table_name='chat_conversations')
    op.drop_index('ix_chat_last_message', table_name='chat_conversations')
    op.drop_index('ix_chat_conversations_member_id', table_name='chat_conversations')
    op.drop_table('chat_conversations')
    
    op.drop_index('ix_historical_status', table_name='historical_analyses')
    op.drop_index('ix_historical_member_created', table_name='historical_analyses')
    op.drop_index('ix_historical_analyses_member_id', table_name='historical_analyses')
    op.drop_table('historical_analyses')
    
    op.drop_index('ix_summaries_ticket_status', table_name='summaries')
    op.drop_index('ix_summaries_ticket_number', table_name='summaries')
    op.drop_index('ix_summaries_member_id', table_name='summaries')
    op.drop_index('ix_summaries_member_created', table_name='summaries')
    op.drop_table('summaries')
