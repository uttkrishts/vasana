"""Core utilities for the health summary system."""

from .database import (
    DatabaseTransaction,
    execute_batch,
    execute_query,
    fetch_dataframe,
    fetch_dict,
    fetch_one_dict,
    fetch_scalar,
)
from .parallel import batch_parallel, run_parallel, run_parallel_dict
from .serialization import deserialize_datetime, model_to_dict, serialize_for_json
from .validation import (
    validate_date_range,
    validate_email,
    validate_event_id,
    validate_field_list,
    validate_limit,
    validate_ticket_number,
    validate_user_id,
)

__all__ = [
    # Database utilities
    "execute_query",
    "execute_batch",
    "fetch_dict",
    "fetch_one_dict",
    "fetch_dataframe",
    "fetch_scalar",
    "DatabaseTransaction",
    # Parallel execution
    "run_parallel",
    "run_parallel_dict",
    "batch_parallel",
    # Serialization
    "serialize_for_json",
    "deserialize_datetime",
    "model_to_dict",
    # Validation
    "validate_ticket_number",
    "validate_user_id",
    "validate_event_id",
    "validate_date_range",
    "validate_field_list",
    "validate_email",
    "validate_limit",
]
