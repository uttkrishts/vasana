"""
Centralized database connection management.

Provides a unified interface for managing database connections
across all services.
"""

import logging
from contextlib import contextmanager
from typing import Generator

import psycopg2

from backend.config.settings import settings

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages database connections with consistent configuration."""

    def __init__(self, schema: str = None):
        """
        Initialize connection manager.

        Args:
            schema: Database schema to use (defaults to settings)
        """
        self.schema = schema or settings.database.db_schema
        self.conn_params = settings.database.psycopg2_connection_params

    def get_connection(self):
        """
        Get a new database connection.

        Returns:
            Database connection

        Raises:
            Exception: If connection fails
        """
        try:
            conn = psycopg2.connect(**self.conn_params)
            logger.debug("Database connection established")
            return conn
        except Exception as e:
            logger.error(f"Failed to establish database connection: {e}")
            raise

    @contextmanager
    def connection(self, readonly: bool = False, autocommit: bool = False) -> Generator:
        """
        Context manager for database connections.

        Args:
            readonly: Set connection to readonly mode
            autocommit: Set connection to autocommit mode

        Yields:
            Database connection

        Example:
            with connection_manager.connection() as conn:
                # Use connection
                pass
        """
        conn = None
        try:
            conn = self.get_connection()

            if readonly or autocommit:
                conn.set_session(readonly=readonly, autocommit=autocommit)

            yield conn

            # Commit if not in autocommit mode
            if not autocommit and not readonly:
                conn.commit()

        except Exception as e:
            if conn and not autocommit:
                conn.rollback()
                logger.error(f"Transaction rolled back due to error: {e}")
            raise
        finally:
            if conn:
                conn.close()
                logger.debug("Database connection closed")


# Global connection manager instance
_connection_manager = None


def get_connection_manager(schema: str = None) -> ConnectionManager:
    """
    Get the global connection manager instance.

    Args:
        schema: Optional database schema

    Returns:
        ConnectionManager instance
    """
    global _connection_manager
    if _connection_manager is None or schema is not None:
        _connection_manager = ConnectionManager(schema=schema)
    return _connection_manager
