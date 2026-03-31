"""Summary storage and reference management for efficient multi-agent communication."""

import hashlib
import json
import time
from collections import OrderedDict
from threading import Lock
from typing import Any, Optional


class SummaryStore:
    """
    Thread-safe storage for summaries with reference-based retrieval.
    Reduces token usage by storing large summaries and passing only references.
    Implements LRU cache with max size and TTL to prevent memory leaks.

    Behavior:
    - Max size: When max_size items reached, least-recently-used items are evicted
    - TTL: Items expire ttl_seconds after insertion (not refreshed on access)
    - LRU: Items accessed via retrieve() are marked as recently used
    - Serialization: Stored data must be JSON-serializable (dict/list) or have a stable str() representation
    - Cleanup: Runs periodically (every cleanup_interval seconds) or when store is 90% full

    Eviction policy:
    1. Expired items are removed first (TTL-based cleanup)
    2. If still at max_size, least-recently-used items are evicted
    3. Most recently accessed/inserted items are preserved

    Performance considerations:
    - store(): O(1) most of the time, O(n) when cleanup runs (every ~60s by default)
    - retrieve(): O(1), may remove one expired item
    - size(): O(1) but may include expired items, use size_live() for accuracy
    - list_references(): O(n) always (forces cleanup for accuracy)
    """

    def __init__(
        self, max_size: int = 1000, ttl_seconds: int = 3600, cleanup_interval: int = 60
    ):
        """
        Initialize the summary store.

        Args:
            max_size: Maximum number of items to store (must be >= 1)
            ttl_seconds: Time-to-live for items in seconds since insertion (default 1 hour)
            cleanup_interval: Minimum seconds between cleanup operations (default 60s)

        Raises:
            ValueError: If max_size < 1
        """
        if max_size < 1:
            raise ValueError(f"max_size must be >= 1, got {max_size}")

        self._store: OrderedDict[str, tuple[Any, float]] = (
            OrderedDict()
        )  # ref_id -> (data, inserted_at)
        self._lock = Lock()
        self._max_size = max_size
        self._ttl_seconds = ttl_seconds
        self._cleanup_interval = cleanup_interval
        self._last_cleanup = 0.0  # Track last cleanup time (monotonic)
        self._run_context: Optional[dict] = (
            None  # {member_id, ticket_number} for current run
        )

    def _evict_if_needed(self):
        """
        Evict least-recently-used items if max size exceeded.

        Note: Must be called while holding self._lock.
        Removes items from front of OrderedDict (least recently accessed/inserted).
        """
        while len(self._store) >= self._max_size:
            self._store.popitem(last=False)  # Remove least-recently-used item

    def _should_cleanup(self) -> bool:
        """
        Check if cleanup should run based on cooldown interval.

        Note: Must be called while holding self._lock.

        Returns:
            True if cleanup should run (cooldown expired or high load)
        """
        current_time = time.monotonic()
        time_since_last = current_time - self._last_cleanup

        # Run cleanup if:
        # 1. Cooldown interval has passed, OR
        # 2. Store is over 90% full (high load situation)
        should_run = time_since_last >= self._cleanup_interval or len(self._store) > (
            self._max_size * 0.9
        )

        return should_run

    def _cleanup_expired(self, force: bool = False):
        """
        Remove expired items based on TTL (time since insertion).

        Args:
            force: If True, skip cooldown check and always cleanup

        Note: Must be called while holding self._lock.
        Uses monotonic clock to avoid issues with system clock changes.
        Skips cleanup if called too frequently (unless force=True).
        """
        # Skip if cleanup was recent (unless forced)
        if not force and not self._should_cleanup():
            return

        current_time = time.monotonic()
        expired_keys = [
            ref_id
            for ref_id, (_, inserted_at) in self._store.items()
            if current_time - inserted_at > self._ttl_seconds
        ]
        for key in expired_keys:
            del self._store[key]

        # Update last cleanup time
        self._last_cleanup = current_time

    def store(self, data: Any, prefix: str = "summary") -> str:
        """
        Store data and return a reference ID.

        Args:
            data: Data to store. Should be JSON-serializable (dict/list) or have
                  a stable str() representation. For best results, use dict/list.
            prefix: Prefix for the reference ID

        Returns:
            Reference ID in format: <REF:prefix_hash>

        Performance:
            - Usually O(1) - fast insertion
            - O(n) when cleanup runs (every ~60s or when 90% full)
            - May trigger LRU eviction if at max_size

        Note:
            - Items expire TTL seconds after insertion (not refreshed on access)
            - May trigger eviction of least-recently-used items if max_size reached
            - Hash is deterministic: same data + prefix = same ref_id
            - Cleanup runs periodically, not on every call (performance optimized)
        """
        with self._lock:
            # Cleanup expired items first (frees space)
            self._cleanup_expired()

            # Generate a hash-based ID
            # Use JSON for dicts/lists to ensure deterministic serialization
            if isinstance(data, (dict, list)):
                data_str = json.dumps(data, sort_keys=True, ensure_ascii=False)
            else:
                # For other types, use repr() - may not be stable for custom objects
                data_str = repr(data)

            hash_digest = hashlib.sha256(data_str.encode()).hexdigest()[:12]
            ref_id = f"<REF:{prefix}_{hash_digest}>"

            # Evict least-recently-used items if needed before storing
            self._evict_if_needed()

            # Store the data with insertion timestamp (monotonic clock)
            self._store[ref_id] = (data, time.monotonic())

            return ref_id

    def retrieve(self, ref_id: str) -> Optional[Any]:
        """
        Retrieve data by reference ID.

        Args:
            ref_id: Reference ID

        Returns:
            Stored data or None if not found or expired

        Note:
            - Marks item as recently used (protects from LRU eviction)
            - Does NOT refresh TTL (expiration time is based on insertion)
            - Expired items are removed and return None
        """
        with self._lock:
            item = self._store.get(ref_id)
            if item:
                data, inserted_at = item
                # Check if expired (based on insertion time, using monotonic clock)
                if time.monotonic() - inserted_at > self._ttl_seconds:
                    del self._store[ref_id]
                    return None
                # Move to end (mark as recently used for LRU, does NOT refresh TTL)
                self._store.move_to_end(ref_id)
                return data
            return None

    def is_reference(self, value: str) -> bool:
        """
        Check if a string is a reference ID.

        Args:
            value: String to check

        Returns:
            True if value is a reference ID
        """
        return (
            isinstance(value, str) and value.startswith("<REF:") and value.endswith(">")
        )

    def resolve(self, value: Any) -> Any:
        """
        Resolve a value - if it's a reference, return stored data, otherwise return as-is.

        Args:
            value: Value to resolve (can be reference ID or actual data)

        Returns:
            Resolved data
        """
        if isinstance(value, str) and self.is_reference(value):
            resolved = self.retrieve(value)
            return resolved if resolved is not None else value
        return value

    def set_run_context(self, member_id: str, ticket_number: int) -> None:
        """Set the current run context (member_id + ticket_number) for worker DB saves."""
        with self._lock:
            self._run_context = {"member_id": member_id, "ticket_number": ticket_number}

    def get_run_context(self) -> Optional[dict]:
        """Get the current run context. Returns None if not set."""
        with self._lock:
            return self._run_context

    def clear(self):
        """
        Clear all stored summaries.

        Note: Resets the store to empty state. Use with caution in production.
        """
        with self._lock:
            self._store.clear()
            self._run_context = None  # Reset run context on clear

    def size(self) -> int:
        """
        Get the number of currently stored items (may include expired items).

        Returns:
            Number of items in store (including potentially expired items)

        Warning: This is a fast O(1) operation but may include expired items
                 that haven't been cleaned up yet. Use size_live() for accurate
                 count of non-expired items.
        """
        with self._lock:
            return len(self._store)

    def size_live(self) -> int:
        """
        Get the number of live (non-expired) items in store.

        Returns:
            Number of non-expired items

        Note: This triggers cleanup and is O(n), so it's more expensive than size().
              Use when you need an accurate count of live entries.
        """
        with self._lock:
            self._cleanup_expired(force=True)
            return len(self._store)

    def __len__(self) -> int:
        """
        Get the number of currently stored items (may include expired items).
        Enables len(store) syntax. Uses fast size() method.

        Returns:
            Number of items in store (including potentially expired items)
        """
        return self.size()

    def list_references(self, prefix: Optional[str] = None) -> list[str]:
        """
        List all reference IDs, optionally filtered by prefix.
        Always cleans up expired items before listing.

        Args:
            prefix: Optional prefix to filter references (e.g., "labs_report")

        Returns:
            List of live (non-expired) reference IDs

        Note: Forces cleanup to ensure returned references are valid.
              This is O(n) but ensures accuracy.
        """
        with self._lock:
            # Force cleanup to ensure we only return live references
            self._cleanup_expired(force=True)

            if prefix:
                return [
                    ref_id
                    for ref_id in self._store.keys()
                    if ref_id.startswith(f"<REF:{prefix}_")
                ]
            return list(self._store.keys())

    def clear_by_prefix(self, prefix: str):
        """
        Clear all items with a specific prefix (e.g., clear all data for a ticket).

        Args:
            prefix: Prefix to match (e.g., "ticket_12345")
        """
        with self._lock:
            keys_to_delete = [
                ref_id
                for ref_id in self._store.keys()
                if ref_id.startswith(f"<REF:{prefix}_")
            ]
            for key in keys_to_delete:
                del self._store[key]


# Global singleton instance
_summary_store = None
_store_lock = Lock()


def get_summary_store() -> SummaryStore:
    """Get the global summary store instance."""
    global _summary_store
    if _summary_store is None:
        with _store_lock:
            if _summary_store is None:
                _summary_store = SummaryStore()
    return _summary_store


def reset_summary_store():
    """Reset the global summary store (useful for testing or new sessions)."""
    global _summary_store
    with _store_lock:
        if _summary_store is not None:
            _summary_store.clear()
