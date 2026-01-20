"""
Service for event-based user validation and assessment checks.
"""

import logging
from datetime import datetime
from typing import Any, Dict, List

import psycopg2

from backend.config.settings import settings
from backend.core.database.query_builder import create_query_builder
from backend.core.utils.database import fetch_dict, fetch_one_dict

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
        self.qb = create_query_builder(schema=self.schema)

    def get_connection(self):
        """Get a database connection."""
        return psycopg2.connect(**self.conn_params)

    def get_user_tickets(
        self,
        user_id: str,
        event_id: int = None,
    ) -> List[Dict[str, Any]]:
        """
        Fetch all tickets created by a user.
        If event_id is provided, filters by event date range.

        Args:
            user_id: User / patient identifier
            event_id: Optional Event identifier for date filtering

        Returns:
            List of ticket records sorted by ticket_date (newest first)

        Raises:
            ValueError: If tickets are not found
        """
        logger.info(
            f"Fetching tickets for user {user_id}"
            + (f" for event {event_id}" if event_id else "")
        )

        query = self.qb.reset().table("tickets").select("ticket_number", "ticket_date")
        query.where("CAST(user_id AS TEXT) = %s", str(user_id))

        # Filter by event date range if event_id provided
        if event_id:
            try:
                event = self.resolve_event_schedule_by_event_id(event_id)
                query.where(
                    "ticket_date BETWEEN %s AND %s",
                    event["event_timing_start_date"],
                    event["event_timing_end_date"],
                )
            except Exception as e:
                logger.warning(f"Could not resolve event {event_id}: {e}")
                # Continue without date filtering or raise?
                # User specifically asked for event, so raising might be better
                # but let's stick to base reusability -> rely on user_id
                raise

        sql, params = query.order_by("ticket_date DESC").build_select()

        with self.get_connection() as conn:
            tickets = fetch_dict(conn, sql, params)

        if not tickets:
            msg = f"No tickets found for user {user_id}"
            if event_id:
                msg += f" during event {event_id}"
            logger.warning(msg)
            # Return empty list instead of raising error for clearer flow?
            # Original raised ValueError, keeping consistency
            raise ValueError(msg)

        logger.info(f"✅ Found {len(tickets)} ticket(s)")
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

        # Build query using query builder
        sql, params = (
            self.qb.reset()
            .table("event_schedule")
            .select(
                "id AS event_schedule_id",
                "event_timing_start_date",
                "event_timing_end_date",
            )
            .where("event_id = %s", str(event_id))
            .limit(1)
            .build_select()
        )

        with self.get_connection() as conn:
            event = fetch_one_dict(conn, sql, params)

        if not event:
            raise ValueError(f"No event schedule found for event {event_id}")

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

        # Build query using query builder
        sql, params = (
            self.qb.reset()
            .table("member_event_schedule")
            .select("1")
            .where("event_schedule_id = %s", event_schedule_id)
            .where("CAST(user_id AS TEXT) = %s", str(user_id))
            .limit(1)
            .build_select()
        )

        with self.get_connection() as conn:
            result = fetch_one_dict(conn, sql, params)

        if not result:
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

        # Build query using query builder
        sql, params = (
            self.qb.reset()
            .table("tickets")
            .where("CAST(user_id AS TEXT) = %s", str(user_id))
            .where("ticket_date BETWEEN %s AND %s", start_dt, end_dt)
            .build_count()
        )

        with self.get_connection() as conn:
            result = fetch_one_dict(conn, sql, params)

        return result["count"] if result else 0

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
