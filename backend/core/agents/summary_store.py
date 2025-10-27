"""Summary storage and reference management for efficient multi-agent communication."""

import hashlib
import json
from typing import Any, Dict, Optional
from threading import Lock


class SummaryStore:
    """
    Thread-safe storage for summaries with reference-based retrieval.
    Reduces token usage by storing large summaries and passing only references.
    """
    
    def __init__(self):
        """Initialize the summary store."""
        self._store: Dict[str, Any] = {}
        self._lock = Lock()
    
    def store(self, data: Any, prefix: str = "summary") -> str:
        """
        Store data and return a reference ID.
        
        Args:
            data: Data to store (dict, list, string, etc.)
            prefix: Prefix for the reference ID
            
        Returns:
            Reference ID in format: <prefix>_<hash>
        """
        with self._lock:
            # Generate a hash-based ID
            if isinstance(data, (dict, list)):
                data_str = json.dumps(data, sort_keys=True, ensure_ascii=False)
            else:
                data_str = str(data)
            
            hash_digest = hashlib.sha256(data_str.encode()).hexdigest()[:12]
            ref_id = f"<REF:{prefix}_{hash_digest}>"
            
            # Store the data
            self._store[ref_id] = data
            
            return ref_id
    
    def retrieve(self, ref_id: str) -> Optional[Any]:
        """
        Retrieve data by reference ID.
        
        Args:
            ref_id: Reference ID
            
        Returns:
            Stored data or None if not found
        """
        with self._lock:
            return self._store.get(ref_id)
    
    def is_reference(self, value: str) -> bool:
        """
        Check if a string is a reference ID.
        
        Args:
            value: String to check
            
        Returns:
            True if value is a reference ID
        """
        return isinstance(value, str) and value.startswith("<REF:") and value.endswith(">")
    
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
    
    def clear(self):
        """Clear all stored summaries."""
        with self._lock:
            self._store.clear()
    
    def size(self) -> int:
        """Get the number of stored items."""
        with self._lock:
            return len(self._store)
    
    def list_references(self, prefix: Optional[str] = None) -> list[str]:
        """
        List all reference IDs, optionally filtered by prefix.
        
        Args:
            prefix: Optional prefix to filter references (e.g., "labs_report")
            
        Returns:
            List of reference IDs
        """
        with self._lock:
            if prefix:
                return [ref_id for ref_id in self._store.keys() 
                       if ref_id.startswith(f"<REF:{prefix}_")]
            return list(self._store.keys())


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
