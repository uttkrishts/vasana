"""
Service for user-based ticket retrieval and historical health analysis.
"""

import logging
from typing import Any, Dict, List

import psycopg2
from psycopg2.extras import RealDictCursor

from backend.config.settings import settings

logger = logging.getLogger(__name__)


class UserService:
    """Service for managing user tickets and historical health data."""

    def __init__(self, schema: str = None):
        """
        Initialize the user service.

        Args:
            schema: Database schema to use (defaults to settings)
        """
        self.schema = schema or settings.database.db_schema
        self.conn_params = settings.database.psycopg2_connection_params

    def get_connection(self):
        """Get a database connection."""
        return psycopg2.connect(**self.conn_params)

    def fetch_dict(self, conn, sql: str, params: tuple = None) -> List[Dict[str, Any]]:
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

    def get_user_tickets(self, user_id: str) -> List[Dict[str, Any]]:
        """
        Fetch all tickets for a given user.

        Args:
            user_id: User/Patient ID to fetch tickets for

        Returns:
            List of tickets sorted by date (newest first)

        Raises:
            ValueError: If user doesn't exist or has no tickets
        """
        logger.info(f"Fetching tickets for user {user_id}...")

        s = self.schema
        # Query tickets - adjust the column name based on your schema
        # Common column names: user_id, patient_id, user_id, patientid
        sql = f"""
            SELECT ticket_number, ticket_date
            FROM {s}.tickets
            WHERE CAST(user_id AS TEXT) = %s
            ORDER BY ticket_date DESC
        """

        try:
            with self.get_connection() as conn:
                conn.set_session(readonly=True, autocommit=True)
                tickets = self.fetch_dict(conn, sql, (str(user_id),))

            if not tickets:
                raise ValueError(f"No tickets found for user {user_id}")

            logger.info(f"✅ Found {len(tickets)} ticket(s) for user {user_id}")
            return tickets

        except psycopg2.Error as e:
            logger.error(f"❌ Database error fetching tickets for user {user_id}: {e}")
            raise e
        except Exception as e:
            logger.exception(f"❌ Error fetching tickets for user {user_id}")
            raise

    def get_latest_ticket(self, user_id: str) -> int:
        """
        Get the latest ticket number for a user.

        Args:
            user_id: User/Patient ID

        Returns:
            Latest ticket number
        """
        logger.info(f"Fetching latest ticket for user {user_id}...")

        # Query tickets - adjust the column name based on your schema
        # Common column names: user_id, patient_id, user_id, patientid
        sql = f"""
            SELECT ticket_number
            FROM {self.schema}.tickets
            WHERE user_id = %s
            ORDER BY ticket_date DESC
            LIMIT 1
        """

        try:
            with self.get_connection() as conn:
                conn.set_session(readonly=True, autocommit=True)
                latest_ticket = self.fetch_dict(conn, sql, (str(user_id),))

            if not latest_ticket:
                raise ValueError(f"No tickets found for user {user_id}")

            logger.info(f"✅ Found latest ticket for user {user_id}")
            return latest_ticket[0]["ticket_number"]

        except psycopg2.Error as e:
            logger.error(
                f"❌ Database error fetching latest ticket for user {user_id}: {e}"
            )
            raise e
        except Exception as e:
            logger.exception(f"❌ Error fetching latest ticket for user {user_id}")
            raise

    def validate_user_exists(self, user_id: str) -> bool:
        """
        Check if a user exists in the database.

        Args:
            user_id: User/Patient ID to validate

        Returns:
            True if user exists, False otherwise
        """
        logger.info(f"Validating user {user_id}...")

        s = self.schema
        sql = f"""
            SELECT DISTINCT user_id
            FROM {s}.tickets
            WHERE CAST(user_id AS TEXT) = %s
            LIMIT 1
        """

        try:
            with self.get_connection() as conn:
                conn.set_session(readonly=True, autocommit=True)
                results = self.fetch_dict(conn, sql, (str(user_id),))
                exists = len(results) > 0

            if exists:
                logger.info(f"✅ User {user_id} exists")
            else:
                logger.warning(f"⚠️  User {user_id} does not exist")

            return exists
        except Exception as e:
            logger.error(f"❌ Error validating user {user_id}: {e}")
            return False


# Convenience function
def get_user_service(schema: str = None) -> UserService:
    """
    Get an instance of the UserService.

    Args:
        schema: Optional database schema

    Returns:
        UserService instance
    """
    return UserService(schema=schema)
