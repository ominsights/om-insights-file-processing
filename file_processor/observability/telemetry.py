# file_processor/observability/telemetry.py
"""
Centralized Telemetry Coordinator for document processing.

Provides structured logging and tracing for the document processing pipeline:
- Phase-level timing (gate, parse, chunk, embed, store)
- Error tracking with full context
- Document lifecycle tracking

Usage:
    telemetry = TelemetryCoordinator(...)
    
    with telemetry.track_document(context) as tracker:
        tracker.start_phase("parsing")
        # ... do work ...
        tracker.end_phase("parsing", metadata={"parser": "llamaparse"})
        
        tracker.complete(status="success", chunks_count=15)
"""

import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Dict, Any, Optional, List

from shared_layer.logging import StructuredLogger, LogContext


logger = StructuredLogger.get_logger("file-processor")


@dataclass
class DocumentContext:
    """Context for a document being processed."""
    trace_id: str
    document_id: str
    business_id: str
    user_id: Optional[str] = None
    filename: Optional[str] = None
    file_size_bytes: Optional[int] = None
    start_time: float = field(default_factory=time.time)
    
    # Accumulated metrics
    phase_timings: Dict[str, float] = field(default_factory=dict)
    phase_metadata: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    metrics: Dict[str, Any] = field(default_factory=dict)
    errors: List[Dict[str, Any]] = field(default_factory=list)
    
    def to_log_context(self) -> Dict[str, Any]:
        """Convert to structured logging context."""
        return {
            "trace_id": self.trace_id,
            "document_id": self.document_id,
            "business_id": self.business_id,
            "user_id": self.user_id,
            "filename": self.filename,
        }


class DocumentTracker:
    """
    Tracks a single document through the processing pipeline.
    
    Provides methods to log phases, record metrics, and complete processing.
    All logging is automatically enriched with document context.
    """
    
    def __init__(self, context: DocumentContext):
        self.context = context
        self._phase_start_times: Dict[str, float] = {}
    
    def start_phase(self, phase: str) -> None:
        """Mark the start of a processing phase."""
        self._phase_start_times[phase] = time.time()
        logger.debug(f"Phase started: {phase}", phase=phase)
    
    def end_phase(
        self,
        phase: str,
        status: str = "complete",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Mark the end of a processing phase and log it."""
        duration = None
        if phase in self._phase_start_times:
            duration = time.time() - self._phase_start_times[phase]
            self.context.phase_timings[phase] = duration
        
        if metadata:
            self.context.phase_metadata[phase] = metadata
        
        log_extra = {
            "phase": phase,
            "status": status,
            "duration_ms": round(duration * 1000, 2) if duration else None,
            **(metadata or {})
        }
        
        logger.info(f"Phase: {phase} - {status}", **log_extra)
    
    def record_metric(self, key: str, value: Any) -> None:
        """Record a metric for this document."""
        self.context.metrics[key] = value
    
    def log_error(
        self,
        error: Exception,
        phase: Optional[str] = None,
        context: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Log an error with full context."""
        error_info = {
            "error_type": type(error).__name__,
            "error_message": str(error),
            "phase": phase,
            **(context or {})
        }
        
        self.context.errors.append(error_info)
        
        logger.error(
            f"Error in {phase or 'unknown phase'}: {error}",
            exc_info=error,
            **error_info
        )
    
    def complete(
        self,
        status: str = "success",
        chunks_count: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Mark document processing as complete."""
        total_time = time.time() - self.context.start_time
        self.context.phase_timings["total_time"] = total_time
        
        logger.info(
            f"Document processing completed: {status}",
            status=status,
            total_time_ms=round(total_time * 1000, 2),
            chunks_count=chunks_count,
            phase_count=len(self.context.phase_timings),
            error_count=len(self.context.errors),
            **(metadata or {})
        )


class TelemetryCoordinator:
    """
    Centralized coordinator for all observability concerns.
    
    Provides a single interface for:
    - Structured logging with consistent metadata
    - Distributed tracing via LogContext
    - Error tracking
    """
    
    def __init__(self, min_log_level: str = "INFO"):
        """
        Initialize the Telemetry Coordinator.
        
        Args:
            min_log_level: Minimum log level ("DEBUG", "INFO", "WARNING", "ERROR")
        """
        if min_log_level:
            logger.set_level(min_log_level)
        
        logger.info("TelemetryCoordinator initialized for file-processor")
    
    @contextmanager
    def track_document(
        self,
        document_id: str,
        business_id: str,
        user_id: Optional[str] = None,
        filename: Optional[str] = None,
        file_size_bytes: Optional[int] = None,
        trace_id: Optional[str] = None,
    ):
        """
        Context manager for tracking document processing lifecycle.
        
        Sets up LogContext so all logs within this context include
        document metadata.
        
        Usage:
            with telemetry.track_document(doc_id, biz_id) as tracker:
                tracker.start_phase("parsing")
                # ... do work ...
                tracker.end_phase("parsing")
                tracker.complete(status="success", chunks_count=15)
        
        Args:
            document_id: Document being processed
            business_id: Business that owns the document
            user_id: Optional user who uploaded
            filename: Original filename
            file_size_bytes: File size
            trace_id: Optional trace ID (auto-generated if not provided)
            
        Yields:
            DocumentTracker: Tracker for this document
        """
        trace_id = trace_id or self._generate_trace_id()
        
        context = DocumentContext(
            trace_id=trace_id,
            document_id=document_id,
            business_id=business_id,
            user_id=user_id,
            filename=filename,
            file_size_bytes=file_size_bytes,
        )
        
        # Set LogContext for automatic trace correlation
        LogContext.set(
            trace_id=trace_id,
            document_id=document_id,
            business_id=business_id,
            user_id=user_id,
        )
        
        logger.info(
            "Document processing started",
            filename=filename,
            file_size_bytes=file_size_bytes,
        )
        
        tracker = DocumentTracker(context=context)
        
        try:
            yield tracker
        except Exception as e:
            tracker.log_error(e, phase="document_processing")
            raise
        finally:
            LogContext.clear()
    
    def log_event(
        self,
        event: str,
        level: str = "info",
        metadata: Optional[Dict[str, Any]] = None,
        document_id: Optional[str] = None,
        business_id: Optional[str] = None,
    ) -> None:
        """Log a standalone event."""
        if document_id or business_id:
            LogContext.set(document_id=document_id, business_id=business_id)
        
        log_extra = {"event": event, **(metadata or {})}
        
        log_func = getattr(logger, level, logger.info)
        log_func(event, **log_extra)
    
    @staticmethod
    def _generate_trace_id() -> str:
        """Generate a unique trace ID."""
        return f"doc-{uuid.uuid4().hex[:16]}"
    
    def flush(self) -> None:
        """Flush pending telemetry (no-op with StructuredLogger)."""
        logger.debug("Telemetry flush called")
    
    def shutdown(self) -> None:
        """Shutdown telemetry coordinator."""
        logger.info("TelemetryCoordinator shutdown complete")
