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

    def get_user_tickets(
        self,
        user_id: str,
        event_id: int,
    ) -> List[Dict[str, Any]]:
        """
        Fetch all tickets created by a user during the given event.

        Args:
            user_id: User / patient identifier
            event_id: Event identifier

        Returns:
            List of ticket records sorted by ticket_date (newest first)

        Raises:
            ValueError: If event or tickets are not found
        """
        logger.info(f"Fetching tickets for user {user_id} for event {event_id}")

        # Resolve event → start/end dates
        event = self.resolve_event_schedule_by_event_id(event_id)

        s = self.schema
        sql = f"""
            SELECT
                ticket_number,
                ticket_date
            FROM {s}.tickets
            WHERE CAST(user_id AS TEXT) = %s
            AND ticket_date BETWEEN %s AND %s
            ORDER BY ticket_date DESC
        """

        with self.get_connection() as conn:
            tickets = self.fetch_dict(
                conn,
                sql,
                (
                    str(user_id),
                    event["event_timing_start_date"],
                    event["event_timing_end_date"],
                ),
            )

        if not tickets:
            raise ValueError(
                f"No tickets found for user {user_id} during event {event_id}"
            )

        logger.info(f"✅ Found {len(tickets)} ticket(s) for event {event_id}")
        return tickets

    def resolve_event_schedule_by_event_id(self, event_id: str) -> Dict[str, Any]:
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
        logger.info(f"Resolving event schedule for event id {event_id}")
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
            rows = self.fetch_dict(conn, sql, (str(event_id),))

        if not rows:
            raise ValueError(f"No event schedule found for event {event_id}")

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
        logger.info(
            f"Validating user {user_id} for event schedule id {event_schedule_id}"
        )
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
                f"User {user_id} is not linked to event {event_schedule_id}"
            )

    def count_tickets_in_event_window(
        self,
        user_id: str,
        start_dt: datetime,
        end_dt: datetime,
    ) -> int:
        """
        Count tickets created by the user within the event window.

        Args:
            user_id: User / member identifier
            start_dt: Event start datetime
            end_dt: Event end datetime

        Returns:
            Number of tickets created during the event period
        """
        logger.info(
            f"Counting tickets for user {user_id} between {start_dt} and {end_dt}"
        )

        s = self.schema
        sql = f"""
            SELECT COUNT(*) AS count
            FROM {s}.tickets
            WHERE CAST(user_id AS TEXT) = %s
            AND ticket_date BETWEEN %s AND %s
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
        Validate user for an event and check ticket activity.

        Flow:
        1. Resolve event schedule using event_id
        2. Validate user membership
        3. Count tickets created within event window
        """
        logger.info(f"Validating event {event_id} for user {user_id}")

        event = self.resolve_event_schedule_by_event_id(event_id)

        self.validate_event_member(
            event_schedule_id=event["event_schedule_id"],
            user_id=user_id,
        )

        ticket_count = self.count_tickets_in_event_window(
            user_id=user_id,
            start_dt=event["event_timing_start_date"],
            end_dt=event["event_timing_end_date"],
        )

        return {
            "event_id": event_id,
            "event_schedule_id": event["event_schedule_id"],
            "event_start": event["event_timing_start_date"],
            "event_end": event["event_timing_end_date"],
            "ticket_count": ticket_count,
            "has_ticket": ticket_count > 0,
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
