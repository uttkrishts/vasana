"""Database package for the Health Summary System."""

from .models import (
    Summary,
    HistoricalAnalysis,
    AssessmentAnalysis,
    ChatConversation,
    ChatMessage
)
from .session import get_db_session, init_database, get_db_session_context
from .cache_session import get_cache_db_session, init_cache_database, get_cache_db_session_context
from .base import Base
from .repositories import (
    summary_repo, historical_analysis_repo,
    assessment_analysis_repo, chat_repo
)

__all__ = [
    'Base',
    'Summary',
    'HistoricalAnalysis',
    'AssessmentAnalysis',
    'ChatConversation',
    'ChatMessage',
    'get_db_session',
    'get_db_session_context',
    'init_database',
    'get_cache_db_session',
    'get_cache_db_session_context',
    'init_cache_database',
    'summary_repo',
    'historical_analysis_repo',
    'assessment_analysis_repo',
    'chat_repo'
]
