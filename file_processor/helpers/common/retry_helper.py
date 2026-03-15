# file_processor/helpers/common/retry_helper.py
"""
Retry helper with exponential backoff.

Provides a simple retry mechanism for operations that may fail transiently.
"""

import time
from typing import Callable, TypeVar, Optional

from shared_layer.logging import StructuredLogger

logger = StructuredLogger.get_logger("retry-helper")

T = TypeVar("T")


class RetryHelper:
    """Helper for retrying operations with exponential backoff."""
    
    @staticmethod
    def retry(
        operation: Callable[[], T],
        operation_name: str,
        max_attempts: int = 3,
        delay: float = 1.0,
        backoff_multiplier: float = 2.0,
        exceptions: Optional[tuple] = None,
    ) -> T:
        """
        Retry an operation with exponential backoff.
        
        Args:
            operation: Callable to execute
            operation_name: Name for logging
            max_attempts: Maximum number of attempts
            delay: Initial delay between retries (seconds)
            backoff_multiplier: Multiplier for exponential backoff
            exceptions: Tuple of exceptions to catch (default: all)
            
        Returns:
            Result of the operation
            
        Raises:
            Exception: If all retries fail
        """
        exceptions = exceptions or (Exception,)
        last_exception = None
        
        for attempt in range(1, max_attempts + 1):
            try:
                return operation()
            except exceptions as e:
                last_exception = e
                
                if attempt < max_attempts:
                    wait_time = delay * (backoff_multiplier ** (attempt - 1))
                    logger.warning(
                        f"Retry {attempt}/{max_attempts} for {operation_name}",
                        operation=operation_name,
                        attempt=attempt,
                        max_attempts=max_attempts,
                        wait_time=wait_time,
                        error=str(e),
                    )
                    time.sleep(wait_time)
                else:
                    logger.error(
                        f"Max retries exceeded for {operation_name}",
                        operation=operation_name,
                        attempts=max_attempts,
                        error=str(e),
                    )
        
        raise last_exception or Exception(f"Max retries exceeded for {operation_name}")