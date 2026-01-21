"""
Database utility functions.

Provides reusable database connection and query execution helpers
to eliminate code duplication across services.
"""

import logging
from typing import Any, Dict, List

import pandas as pd
import psycopg2
from psycopg2.extras import RealDictCursor

logger = logging.getLogger(__name__)


def execute_query(conn, sql: str, params: tuple = None) -> None:
    """
    Execute a SQL query without returning results.

    Args:
        conn: Database connection
        sql: SQL query string
        params: Query parameters

    Raises:
        Exception: If query execution fails
    """
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        conn.commit()


def fetch_dict(conn, sql: str, params: tuple = None) -> List[Dict[str, Any]]:
    """
    Execute SQL query and return results as list of dictionaries.

    Args:
        conn: Database connection
        sql: SQL query string
        params: Query parameters

    Returns:
        List of dictionaries with query results
    """
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params or ())
        return [dict(row) for row in cur.fetchall()]


def fetch_one_dict(conn, sql: str, params: tuple = None) -> Dict[str, Any] | None:
    """
    Execute SQL query and return first result as dictionary.

    Args:
        conn: Database connection
        sql: SQL query string
        params: Query parameters

    Returns:
        Dictionary with query result or None if no results
    """
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params or ())
        row = cur.fetchone()
        return dict(row) if row else None


def fetch_dataframe(conn, sql: str, params: tuple = None) -> pd.DataFrame:
    """
    Execute SQL query and return results as pandas DataFrame.

    Args:
        conn: Database connection
        sql: SQL query string
        params: Query parameters

    Returns:
        DataFrame with query results
    """
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        colnames = [desc[0] for desc in cur.description]
        rows = cur.fetchall()
    return pd.DataFrame(rows, columns=colnames)


def fetch_scalar(conn, sql: str, params: tuple = None) -> Any:
    """
    Execute SQL query and return first column of first row.

    Useful for COUNT queries or single value retrieval.

    Args:
        conn: Database connection
        sql: SQL query string
        params: Query parameters

    Returns:
        Single value or None if no results
    """
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        row = cur.fetchone()
        return row[0] if row else None


def execute_batch(conn, sql: str, params_list: List[tuple]) -> None:
    """
    Execute a SQL query multiple times with different parameters.

    Useful for bulk inserts or updates.

    Args:
        conn: Database connection
        sql: SQL query string
        params_list: List of parameter tuples

    Raises:
        Exception: If query execution fails
    """
    with conn.cursor() as cur:
        for params in params_list:
            cur.execute(sql, params)
        conn.commit()


class DatabaseTransaction:
    """Context manager for database transactions."""

    def __init__(self, conn):
        """
        Initialize transaction context manager.

        Args:
            conn: Database connection
        """
        self.conn = conn
        self.committed = False

    def __enter__(self):
        """Begin transaction."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Commit or rollback transaction based on exception."""
        if exc_type is None and not self.committed:
            self.conn.commit()
        elif exc_type is not None:
            self.conn.rollback()
            logger.error(
                f"Transaction rolled back due to {exc_type.__name__}: {exc_val}"
            )
        return False

    def commit(self):
        """Manually commit transaction."""
        self.conn.commit()
        self.committed = True

    def rollback(self):
        """Manually rollback transaction."""
        self.conn.rollback()
