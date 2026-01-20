"""
Data serialization utilities.

Provides functions for serializing Python objects to JSON-compatible formats,
handling datetime objects and other non-serializable types.
"""

from datetime import date, datetime
from typing import Any


def serialize_for_json(obj: Any) -> Any:
    """
    Serialize objects for JSON storage, handling datetime objects.

    Args:
        obj: Object to serialize

    Returns:
        JSON-serializable version of the object
    """
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    elif isinstance(obj, dict):
        return {key: serialize_for_json(value) for key, value in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [serialize_for_json(item) for item in obj]
    elif isinstance(obj, set):
        return [serialize_for_json(item) for item in obj]
    else:
        return obj


def deserialize_datetime(iso_string: str) -> datetime:
    """
    Deserialize ISO format datetime string.

    Args:
        iso_string: ISO format datetime string

    Returns:
        datetime object

    Raises:
        ValueError: If string is not valid ISO format
    """
    return datetime.fromisoformat(iso_string)


def model_to_dict(model_instance, exclude: list[str] = None) -> dict:
    """
    Convert SQLAlchemy model instance to dictionary.

    Args:
        model_instance: SQLAlchemy model instance
        exclude: List of fields to exclude

    Returns:
        Dictionary representation of model
    """
    exclude = exclude or []
    result = {}

    for column in model_instance.__table__.columns:
        if column.name not in exclude:
            value = getattr(model_instance, column.name)
            result[column.name] = serialize_for_json(value)

    return result
