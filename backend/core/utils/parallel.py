"""
Parallel execution utilities for concurrent processing.
"""

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, List, Dict, Any, Optional

logger = logging.getLogger(__name__)


def run_parallel(
    func: Callable,
    items: List[Any],
    max_workers: Optional[int] = None,
    return_exceptions: bool = True,
    timeout: Optional[float] = None,
    progress_callback: Optional[Callable[[int, int], None]] = None
) -> List[Any]:
    """
    Execute a function in parallel for multiple items.
    
    Args:
        func: Function to execute (should accept single item as argument)
        items: List of items to process
        max_workers: Maximum number of parallel workers (default: min(32, cpu_count + 4))
        return_exceptions: If True, exceptions are returned in results instead of raised
        timeout: Timeout in seconds for each task
        
    Returns:
        List of results in the same order as items
        
    Example:
        def process_item(item):
            return item * 2
        
        results = run_parallel(process_item, [1, 2, 3, 4])
        # results = [2, 4, 6, 8]
    """
    if not items:
        return []
    
    if len(items) == 1:
        # Don't use threading for single item
        try:
            return [func(items[0])]
        except Exception as e:
            if return_exceptions:
                return [e]
            raise
    
    results = [None] * len(items)
    completed_count = 0
    total_count = len(items)
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all tasks with their index
        future_to_index = {
            executor.submit(func, item): idx 
            for idx, item in enumerate(items)
        }
        
        # Collect results as they complete
        for future in as_completed(future_to_index, timeout=timeout):
            idx = future_to_index[future]
            try:
                results[idx] = future.result()
            except Exception as e:
                if return_exceptions:
                    results[idx] = e
                    logger.warning(f"Task {idx} failed: {e}")
                else:
                    raise
            
            # Update progress
            completed_count += 1
            if progress_callback:
                progress_callback(completed_count, total_count)
    
    return results


def run_parallel_dict(
    func: Callable,
    items_dict: Dict[str, Any],
    max_workers: Optional[int] = None,
    return_exceptions: bool = True,
    timeout: Optional[float] = None,
    progress_callback: Optional[Callable[[int, int], None]] = None
) -> Dict[str, Any]:
    """
    Execute a function in parallel for dictionary items.
    
    Args:
        func: Function to execute (should accept (key, value) as arguments)
        items_dict: Dictionary of items to process
        max_workers: Maximum number of parallel workers
        return_exceptions: If True, exceptions are returned in results
        timeout: Timeout in seconds for each task
        progress_callback: Optional callback function(completed, total) for progress updates
        
    Returns:
        Dictionary with results for each key
        
    Example:
        def process_item(key, value):
            return value * 2
        
        results = run_parallel_dict(process_item, {'a': 1, 'b': 2})
        # results = {'a': 2, 'b': 4}
    """
    if not items_dict:
        return {}
    
    keys = list(items_dict.keys())
    values = list(items_dict.values())
    
    # Create partial function that accepts single item
    def process_kv_pair(kv_tuple):
        key, value = kv_tuple
        return func(key, value)
    
    results = run_parallel(
        process_kv_pair,
        list(zip(keys, values)),
        max_workers=max_workers,
        return_exceptions=return_exceptions,
        timeout=timeout
    )
    
    return dict(zip(keys, results))


def batch_parallel(
    func: Callable,
    items: List[Any],
    batch_size: int = 10,
    max_workers: Optional[int] = None
) -> List[Any]:
    """
    Process items in parallel batches.
    
    Useful when you have many items and want to limit memory usage
    or when items need to be processed in groups.
    
    Args:
        func: Function to execute
        items: List of items to process
        batch_size: Number of items to process in each batch
        max_workers: Maximum number of parallel workers per batch
        
    Returns:
        List of all results
    """
    all_results = []
    
    for i in range(0, len(items), batch_size):
        batch = items[i:i + batch_size]
        logger.info(f"Processing batch {i//batch_size + 1} ({len(batch)} items)")
        
        batch_results = run_parallel(func, batch, max_workers=max_workers)
        all_results.extend(batch_results)
    
    return all_results
