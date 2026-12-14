from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import StrEnum
from typing import Iterator
from uuid import uuid4

from rollingstone_common.configuration import get_settings


# ---------------------------------------------------------
# Actor Types
# ---------------------------------------------------------

class ActorType(StrEnum):
    HUMAN = "HUMAN"
    AI_EMPLOYEE = "AI_EMPLOYEE"
    SYSTEM = "SYSTEM"
    SERVICE_ACCOUNT = "SERVICE_ACCOUNT"


# ---------------------------------------------------------
# Utility Functions
# ---------------------------------------------------------

def generate_id() -> str:
    return str(uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------
# Execution Context Model
# ---------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ExecutionContext:
    """
    Immutable execution context shared across HTTP requests,
    MCP invocations, LLM calls and governance audit events.
    """

    execution_id: str = field(default_factory=generate_id)
    correlation_id: str = field(default_factory=generate_id)

    conversation_id: str | None = None
    parent_execution_id: str | None = None

    actor_subject: str | None = None
    actor_name: str | None = None
    actor_type: ActorType = ActorType.SYSTEM

    application_name: str = field(
        default_factory=lambda: get_settings().application_name
    )

    tenant_id: str | None = None
    session_id: str | None = None

    started_at: datetime = field(default_factory=utc_now)

    def to_dict(self) -> dict:
        """
        Convert the execution context into a JSON-compatible
        dictionary for structured logging and audit persistence.
        """
        result = asdict(self)

        result["started_at"] = self.started_at.isoformat()
        result["actor_type"] = self.actor_type.value

        return result

    def elapsed_ms(self) -> float:
        """
        Return elapsed execution time in milliseconds.
        """
        return round(
            (utc_now() - self.started_at).total_seconds() * 1000,
            3,
        )


# ---------------------------------------------------------
# Context Variable
# ---------------------------------------------------------

_current_execution_context: ContextVar[
    ExecutionContext | None
] = ContextVar(
    "rollingstone_execution_context",
    default=None,
)


# ---------------------------------------------------------
# Context Management
# ---------------------------------------------------------

def get_execution_context(
    required: bool = False,
) -> ExecutionContext | None:
    """
    Retrieve the current execution context.
    """

    context = _current_execution_context.get()

    if required and context is None:
        raise RuntimeError(
            "No active RollingStone execution context"
        )

    return context


@contextmanager
def execution_scope(
    context: ExecutionContext,
) -> Iterator[ExecutionContext]:
    """
    Establish an execution context for the current logical
    operation and restore the previous context on completion.

    Supports nested scopes and asynchronous task isolation.
    """

    token = _current_execution_context.set(context)

    try:
        yield context
    finally:
        _current_execution_context.reset(token)


# ---------------------------------------------------------
# Root Execution Factory
# ---------------------------------------------------------

def create_execution_context(
    *,
    actor_subject: str | None = None,
    actor_name: str | None = None,
    actor_type: ActorType = ActorType.SYSTEM,
    application_name: str | None = None,
    conversation_id: str | None = None,
    correlation_id: str | None = None,
    tenant_id: str | None = None,
    session_id: str | None = None,
) -> ExecutionContext:
    """
    Create a new root execution context.
    """

    return ExecutionContext(
        execution_id=generate_id(),
        correlation_id=correlation_id or generate_id(),
        conversation_id=conversation_id,
        actor_subject=actor_subject,
        actor_name=actor_name,
        actor_type=actor_type,
        application_name=(
            application_name
            or get_settings().application_name
        ),
        tenant_id=tenant_id,
        session_id=session_id,
    )


# ---------------------------------------------------------
# Child Execution Factory
# ---------------------------------------------------------

def create_child_execution_context(
    *,
    application_name: str | None = None,
) -> ExecutionContext:
    """
    Create a child execution while preserving the original
    identity, conversation and correlation information.
    """

    parent = get_execution_context(required=True)

    if parent is None:
        raise RuntimeError("Parent execution context is missing")

    return ExecutionContext(
        execution_id=generate_id(),
        parent_execution_id=parent.execution_id,
        correlation_id=parent.correlation_id,
        conversation_id=parent.conversation_id,
        actor_subject=parent.actor_subject,
        actor_name=parent.actor_name,
        actor_type=parent.actor_type,
        application_name=(
            application_name
            or parent.application_name
        ),
        tenant_id=parent.tenant_id,
        session_id=parent.session_id,
    )


# ---------------------------------------------------------
# HTTP Context Propagation
# ---------------------------------------------------------

def get_context_headers() -> dict[str, str]:
    """
    Generate outbound HTTP context propagation headers.

    These headers are for correlation purposes only.
    They must never replace OAuth2 authentication.
    """

    context = get_execution_context(required=True)

    if context is None:
        raise RuntimeError("Execution context is missing")

    settings = get_settings()

    headers = {
        settings.correlation_header: context.correlation_id,
        "X-Execution-ID": context.execution_id,
    }

    if context.parent_execution_id:
        headers["X-Parent-Execution-ID"] = (
            context.parent_execution_id
        )

    return headers


# ---------------------------------------------------------
# Structured Audit Context
# ---------------------------------------------------------

def get_audit_context() -> dict:
    """
    Return execution metadata for structured audit records.
    """

    context = get_execution_context()

    if context is None:
        return {}

    return context.to_dict()