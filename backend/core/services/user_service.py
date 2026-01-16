"""
Service for event-based user validation and assessment checks.
"""

import logging
from datetime import datetime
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

    def resolve_event_schedule_by_event_id(self, event_id: int) -> Dict[str, Any]:
        """
        Resolve event_schedule details for a given event_id.

        Args:
            event_id: Master event identifier provided by the user

        Returns:
            Dict containing event_schedule_id, event_id,
            event_timing_start_date, event_timing_end_date

        Raises:
            ValueError: If no event schedule exists
        """
        s = self.schema
        sql = f"""
            SELECT
                id AS event_schedule_id,
                event_timing_start_date,
                event_timing_end_date
            FROM {s}.event_schedule
            WHERE event_id = %s
            LIMIT 1
        """
        with self.get_connection() as conn:
            rows = self.fetch_dict(conn, sql, (event_id,))

        if not rows:
            raise ValueError(f"No event schedule found for event id {event_id}")

        event = rows[0]

        if not event["event_timing_start_date"] or not event["event_timing_end_date"]:
            raise ValueError("Event start or end date is missing")

        return event

    def validate_event_member(self, event_schedule_id: int, user_id: str) -> None:
        """
        Validate that the user belongs to the given event schedule.

        Raises:
            ValueError: If user is not linked to the event
        """
        s = self.schema
        sql = f"""
            SELECT 1
            FROM {s}.member_event_schedule
            WHERE event_schedule_id = %s
              AND CAST(user_id AS TEXT) = %s
            LIMIT 1
        """

        with self.get_connection() as conn:
            rows = self.fetch_dict(conn, sql, (event_schedule_id, str(user_id)))

        if not rows:
            raise ValueError(
                f"User {user_id} is not linked to event id {event_schedule_id}"
            )

    def count_assessments_in_event_window(
        self,
        user_id: str,
        start_dt: datetime,
        end_dt: datetime,
    ) -> int:
        """
        Count assessments completed by the user within the event window.
        """
        s = self.schema
        sql = f"""
            SELECT COUNT(*) AS count
            FROM {s}.user_assessment_results
            WHERE CAST(user_id AS TEXT) = %s
              AND completed_at BETWEEN %s AND %s
        """

        with self.get_connection() as conn:
            rows = self.fetch_dict(conn, sql, (str(user_id), start_dt, end_dt))
        return rows[0]["count"] if rows else 0

    def validate_event_and_user(
        self,
        event_id: int,
        user_id: str,
    ) -> Dict[str, Any]:
        """
        Validate user for an event and check assessment completion.

        Flow:
        1. Resolve event schedule using event_id
        2. Validate user membership
        3. Count assessments within event window
        """
        event = self.resolve_event_schedule_by_event_id(event_id)
        self.validate_event_member(
            event_schedule_id=event["event_schedule_id"],
            user_id=user_id,
        )

        assessment_count = self.count_assessments_in_event_window(
            user_id=user_id,
            start_dt=event["event_timing_start_date"],
            end_dt=event["event_timing_end_date"],
        )
        return {
            "event_id": event_id,
            "event_schedule_id": event["event_schedule_id"],
            "event_start": event["event_timing_start_date"],
            "event_end": event["event_timing_end_date"],
            "assessment_count": assessment_count,
            "has_assessment": assessment_count > 0,
        }


def get_user_service(schema: str = None) -> UserService:
    """
    Get an instance of the UserService.

    Args:
        schema: Optional database schema

    Returns:
        UserService instance
    """
    return UserService(schema=schema)
