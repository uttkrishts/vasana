"""Deterministic hashing utilities."""

import hashlib
import json


def hash_source_data(data: dict) -> str:
    """
    Generate a deterministic SHA-256 hash of a data dictionary.

    Uses ``json.dumps`` with ``sort_keys=True`` so that key order never
    affects the result.  ``default=str`` handles datetime/Decimal/etc.

    Args:
        data: Dictionary to hash.

    Returns:
        Hex-digest string (64 chars).
    """
    serialised = json.dumps(data, sort_keys=True, default=str).encode()
    return hashlib.sha256(serialised).hexdigest()
