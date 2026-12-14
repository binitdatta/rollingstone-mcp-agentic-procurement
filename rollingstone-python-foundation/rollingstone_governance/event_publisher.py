import json
import logging
import os

from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import Any

from rollingstone_common.configuration import get_settings
from rollingstone_http.audit_models import HttpExchangeAudit


logger = logging.getLogger(__name__)


# =========================================================
# Audit Publishing Exceptions
# =========================================================

class AuditPublishingError(RuntimeError):
    """
    Raised when an audit event cannot be delivered
    to a configured destination.
    """


# =========================================================
# Publishing Result
# =========================================================

@dataclass(frozen=True, slots=True)
class AuditPublishResult:

    exchange_id: str

    successful_destinations: tuple[str, ...] = ()
    failed_destinations: tuple[str, ...] = ()

    skipped: bool = False

    @property
    def successful(self) -> bool:

        return (
            not self.skipped
            and bool(self.successful_destinations)
            and not self.failed_destinations
        )

    @property
    def partially_successful(self) -> bool:

        return (
            bool(self.successful_destinations)
            and bool(self.failed_destinations)
        )

    def to_dict(self) -> dict[str, Any]:

        return {
            "exchange_id": self.exchange_id,
            "successful": self.successful,
            "partially_successful": (
                self.partially_successful
            ),
            "successful_destinations": list(
                self.successful_destinations
            ),
            "failed_destinations": list(
                self.failed_destinations
            ),
            "skipped": self.skipped,
        }


# =========================================================
# Audit Sink Interface
# =========================================================

class AuditSink(ABC):
    """
    Abstract destination for sanitized HTTP audit records.

    Implementations must never receive raw credentials
    or unredacted HTTP payloads.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def publish(
        self,
        event: HttpExchangeAudit,
    ) -> None:
        raise NotImplementedError

    def close(self) -> None:
        """
        Release resources owned by the audit sink.
        """


# =========================================================
# Console Audit Sink
# =========================================================

class ConsoleAuditSink(AuditSink):
    """
    Publish audit records through Python logging.

    Summary-only mode is the default to avoid unnecessarily
    exposing complete business payloads in terminal logs.
    """

    def __init__(
        self,
        *,
        summary_only: bool = True,
        log_level: int = logging.INFO,
    ) -> None:

        self.summary_only = summary_only
        self.log_level = log_level

        self.logger = logging.getLogger(
            "rollingstone.audit.http"
        )

    @property
    def name(self) -> str:

        return "console"

    def publish(
        self,
        event: HttpExchangeAudit,
    ) -> None:

        if self.summary_only:

            payload = event.to_summary_dict()

        else:

            payload = event.to_audit_dict()

        self.logger.log(
            self.log_level,
            "%s",
            json.dumps(
                payload,
                ensure_ascii=False,
                separators=(",", ":"),
            ),
        )


# =========================================================
# JSONL File Audit Sink
# =========================================================

class JsonlAuditSink(AuditSink):
    """
    Persist sanitized audit records in JSON Lines format.

    Each line contains one complete JSON audit record.
    Thread-safe within this sink instance.
    """

    def __init__(
        self,
        file_path: str | Path,
        *,
        durable_write: bool = False,
    ) -> None:

        self.file_path = Path(file_path)
        self.durable_write = durable_write

        self._lock = RLock()

        self.file_path.parent.mkdir(
            parents=True,
            exist_ok=True,
            mode=0o700,
        )

        flags = (
            os.O_WRONLY
            | os.O_CREAT
            | os.O_APPEND
        )

        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW

        descriptor = os.open(
            self.file_path,
            flags,
            0o600,
        )

        try:
            os.fchmod(descriptor, 0o600)
        finally:
            os.close(descriptor)

    @property
    def name(self) -> str:

        return "jsonl"

    def publish(
        self,
        event: HttpExchangeAudit,
    ) -> None:

        serialized = event.model_dump_json()

        flags = (
            os.O_WRONLY
            | os.O_CREAT
            | os.O_APPEND
        )

        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW

        with self._lock:

            descriptor = os.open(
                self.file_path,
                flags,
                0o600,
            )

            with os.fdopen(
                descriptor,
                "a",
                encoding="utf-8",
            ) as audit_file:

                audit_file.write(serialized)
                audit_file.write("\n")
                audit_file.flush()

                if self.durable_write:
                    os.fsync(audit_file.fileno())

    def read_events(self) -> list[HttpExchangeAudit]:
        """
        Read and deserialize persisted audit records.

        Intended for local development and testing,
        not large-scale production queries.
        """

        events = []

        with self._lock:

            if not self.file_path.exists():
                return events

            with self.file_path.open(
                "r",
                encoding="utf-8",
            ) as audit_file:

                for line in audit_file:

                    if line.strip():

                        events.append(
                            HttpExchangeAudit.model_validate_json(
                                line
                            )
                        )

        return events


# =========================================================
# In-Memory Audit Sink
# =========================================================

class InMemoryAuditSink(AuditSink):
    """
    Bounded, thread-safe audit storage for automated tests
    and temporary development diagnostics.
    """

    def __init__(
        self,
        *,
        max_events: int = 1000,
    ) -> None:

        if max_events <= 0:

            raise ValueError(
                "max_events must be greater than zero"
            )

        self.max_events = max_events

        self._events: deque[HttpExchangeAudit] = deque(
            maxlen=max_events
        )

        self._lock = RLock()
        self._evicted_events = 0

    @property
    def name(self) -> str:

        return "memory"

    def publish(
        self,
        event: HttpExchangeAudit,
    ) -> None:

        with self._lock:

            if len(self._events) == self.max_events:
                self._evicted_events += 1

            self._events.append(
                event.model_copy(deep=True)
            )

    def get_events(self) -> list[HttpExchangeAudit]:

        with self._lock:

            return [
                event.model_copy(deep=True)
                for event in self._events
            ]

    def get_event(
        self,
        exchange_id: str,
    ) -> HttpExchangeAudit | None:

        with self._lock:

            for event in reversed(self._events):

                if event.exchange_id == exchange_id:

                    return event.model_copy(deep=True)

        return None

    def get_by_correlation_id(
        self,
        correlation_id: str,
    ) -> list[HttpExchangeAudit]:

        with self._lock:

            return [
                event.model_copy(deep=True)
                for event in self._events
                if event.correlation_id == correlation_id
            ]

    def get_by_execution_id(
        self,
        execution_id: str,
    ) -> list[HttpExchangeAudit]:

        with self._lock:

            return [
                event.model_copy(deep=True)
                for event in self._events
                if event.execution_id == execution_id
            ]

    @property
    def event_count(self) -> int:

        with self._lock:
            return len(self._events)

    @property
    def evicted_events(self) -> int:

        with self._lock:
            return self._evicted_events

    def clear(self) -> None:

        with self._lock:

            self._events.clear()
            self._evicted_events = 0


# =========================================================
# Composite Audit Event Publisher
# =========================================================

class AuditEventPublisher:
    """
    Publish a standardized HTTP audit event to one or
    more configured audit destinations.

    A failure in one destination does not prevent an
    attempted delivery to other destinations.
    """

    def __init__(
        self,
        *,
        enabled: bool = True,
        fail_on_error: bool = False,
    ) -> None:

        self.enabled = enabled
        self.fail_on_error = fail_on_error

        self._sinks: dict[str, AuditSink] = {}

        self._lock = RLock()

        self._published_events = 0
        self._failed_events = 0
        self._partial_events = 0
        self._skipped_events = 0

    # -----------------------------------------------------
    # Destination Registration
    # -----------------------------------------------------

    def register_sink(
        self,
        sink: AuditSink,
    ) -> None:

        with self._lock:

            if sink.name in self._sinks:

                raise ValueError(
                    f"Audit sink already registered: "
                    f"{sink.name}"
                )

            self._sinks[sink.name] = sink

    def unregister_sink(
        self,
        name: str,
    ) -> None:

        with self._lock:

            sink = self._sinks.pop(name, None)

            if sink is not None:
                sink.close()

    def get_sink(
        self,
        name: str,
    ) -> AuditSink | None:

        with self._lock:
            return self._sinks.get(name)

    @property
    def sink_names(self) -> tuple[str, ...]:

        with self._lock:
            return tuple(self._sinks.keys())

    # -----------------------------------------------------
    # Publish Audit Event
    # -----------------------------------------------------

    def publish(
        self,
        event: HttpExchangeAudit,
    ) -> AuditPublishResult:

        if not self.enabled:

            with self._lock:
                self._skipped_events += 1

            return AuditPublishResult(
                exchange_id=event.exchange_id,
                skipped=True,
            )

        with self._lock:

            if not self._sinks:

                self._failed_events += 1

                raise AuditPublishingError(
                    "No audit destinations configured"
                )

            successful = []
            failed = []

            for name, sink in self._sinks.items():

                try:

                    sink.publish(
                        event.model_copy(deep=True)
                    )

                    successful.append(name)

                except Exception as error:

                    failed.append(name)

                    # Do not log exception messages here.
                    # They could contain sensitive data.

                    logger.error(
                        "Audit publishing failed: "
                        "exchange_id=%s sink=%s "
                        "error_type=%s",
                        event.exchange_id,
                        name,
                        type(error).__name__,
                    )

            result = AuditPublishResult(
                exchange_id=event.exchange_id,
                successful_destinations=tuple(successful),
                failed_destinations=tuple(failed),
            )

            if result.successful:

                self._published_events += 1

            elif result.partially_successful:

                self._partial_events += 1

            else:

                self._failed_events += 1

            if failed and self.fail_on_error:

                raise AuditPublishingError(
                    "Audit delivery failed for "
                    f"exchange {event.exchange_id}; "
                    f"destinations={','.join(failed)}"
                )

            return result

    # -----------------------------------------------------
    # Publisher Statistics
    # -----------------------------------------------------

    def get_statistics(self) -> dict[str, Any]:

        with self._lock:

            return {
                "enabled": self.enabled,
                "fail_on_error": self.fail_on_error,
                "registered_sinks": list(
                    self._sinks.keys()
                ),
                "published_events": (
                    self._published_events
                ),
                "partially_published_events": (
                    self._partial_events
                ),
                "failed_events": self._failed_events,
                "skipped_events": self._skipped_events,
            }

    # -----------------------------------------------------
    # Resource Cleanup
    # -----------------------------------------------------

    def close(self) -> None:

        with self._lock:

            for name, sink in self._sinks.items():

                try:

                    sink.close()

                except Exception as error:

                    logger.error(
                        "Audit sink cleanup failed: "
                        "sink=%s error_type=%s",
                        name,
                        type(error).__name__,
                    )

            self._sinks.clear()


# =========================================================
# Default Audit Publisher Factory
# =========================================================

def create_default_audit_publisher(
    *,
    audit_directory: str | Path = "audit",
    application_name: str | None = None,
    console_enabled: bool = True,
    file_enabled: bool = True,
    memory_enabled: bool = False,
    durable_write: bool = False,
    fail_on_error: bool = False,
) -> AuditEventPublisher:
    """
    Create the default publisher for an AI application
    or MCP server without Docker or external collectors.
    """

    settings = get_settings()

    app_name = (
        application_name
        or settings.application_name
    )

    safe_application_name = "".join(
        character
        if character.isalnum() or character in "-_"
        else "_"
        for character in app_name
    )

    publisher = AuditEventPublisher(
        enabled=settings.http_audit_enabled,
        fail_on_error=fail_on_error,
    )

    if not publisher.enabled:
        return publisher

    if console_enabled:

        publisher.register_sink(
            ConsoleAuditSink(
                summary_only=True
            )
        )

    if file_enabled:

        audit_file = (
            Path(audit_directory)
            / f"{safe_application_name}-http-audit.jsonl"
        )

        publisher.register_sink(
            JsonlAuditSink(
                file_path=audit_file,
                durable_write=durable_write,
            )
        )

    if memory_enabled:

        publisher.register_sink(
            InMemoryAuditSink(
                max_events=1000
            )
        )

    return publisher