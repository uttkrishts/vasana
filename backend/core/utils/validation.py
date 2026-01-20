"""
Data validation utilities.

Provides validation functions for common data types used across the application.
"""

import re
from datetime import datetime
from typing import Any, List, Optional


def validate_ticket_number(ticket_number: Any) -> int:
    """
    Validate and convert ticket number to integer.

    Args:
        ticket_number: Ticket number to validate

    Returns:
        Valid ticket number as integer

    Raises:
        ValueError: If ticket number is invalid
    """
    try:
        ticket_num = int(ticket_number)
        if ticket_num <= 0:
            raise ValueError("Ticket number must be positive")
        return ticket_num
    except (TypeError, ValueError) as e:
        raise ValueError(f"Invalid ticket number: {ticket_number}") from e


def validate_user_id(user_id: Any) -> str:
    """
    Validate user ID.

    Args:
        user_id: User ID to validate

    Returns:
        Valid user ID as string

    Raises:
        ValueError: If user ID is invalid
    """
    if not user_id:
        raise ValueError("User ID cannot be empty")
    return str(user_id)


def validate_event_id(event_id: Any) -> str:
    """
    Validate event ID.

    Args:
        event_id: Event ID to validate

    Returns:
        Valid event ID as string

    Raises:
        ValueError: If event ID is invalid
    """
    if not event_id:
        raise ValueError("Event ID cannot be empty")
    return str(event_id)


def validate_date_range(
    start_date: datetime, end_date: datetime
) -> tuple[datetime, datetime]:
    """
    Validate that start date is before end date.

    Args:
        start_date: Start datetime
        end_date: End datetime

    Returns:
        Tuple of (start_date, end_date)

    Raises:
        ValueError: If date range is invalid
    """
    if not start_date or not end_date:
        raise ValueError("Start and end dates are required")

    if start_date > end_date:
        raise ValueError("Start date must be before end date")

    return start_date, end_date


def validate_field_list(
    fields: Optional[List[str]], allowed_fields: List[str]
) -> List[str]:
    """
    Validate list of field names.

    Args:
        fields: List of field names to validate
        allowed_fields: List of allowed field names

    Returns:
        Validated list of field names

    Raises:
        ValueError: If any field is not allowed
    """
    if not fields:
        return allowed_fields

    invalid_fields = [f for f in fields if f not in allowed_fields]
    if invalid_fields:
        raise ValueError(f"Invalid fields: {', '.join(invalid_fields)}")

    return fields


def validate_email(email: str) -> str:
    """
    Validate email format.

    Args:
        email: Email address to validate

    Returns:
        Valid email address

    Raises:
        ValueError: If email format is invalid
    """
    pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
    if not re.match(pattern, email):
        raise ValueError(f"Invalid email format: {email}")
    return email.lower()


def validate_limit(limit: Optional[int], max_limit: int = 1000) -> int:
    """
    Validate query limit parameter.

    Args:
        limit: Limit value to validate
        max_limit: Maximum allowed limit

    Returns:
        Valid limit value

    Raises:
        ValueError: If limit is invalid
    """
    if limit is None:
        return max_limit

    try:
        limit_int = int(limit)
        if limit_int <= 0:
            raise ValueError("Limit must be positive")
        if limit_int > max_limit:
            raise ValueError(f"Limit cannot exceed {max_limit}")
        return limit_int
    except (TypeError, ValueError) as e:
        raise ValueError(f"Invalid limit: {limit}") from e
