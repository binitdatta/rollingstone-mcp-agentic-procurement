from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


def generate_id() -> str:
    return str(uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


# =========================================================
# Audit Enumerations
# =========================================================

class HttpExchangeType(StrEnum):

    OAUTH2 = "OAUTH2"
    OIDC = "OIDC"
    MCP = "MCP"
    REST_API = "REST_API"
    LLM = "LLM"
    GOVERNANCE = "GOVERNANCE"
    OTHER = "OTHER"


class HttpExchangeStatus(StrEnum):

    STARTED = "STARTED"
    SUCCESS = "SUCCESS"
    CLIENT_ERROR = "CLIENT_ERROR"
    SERVER_ERROR = "SERVER_ERROR"
    TIMEOUT = "TIMEOUT"
    CONNECTION_ERROR = "CONNECTION_ERROR"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class PayloadCaptureStatus(StrEnum):

    CAPTURED = "CAPTURED"
    EMPTY = "EMPTY"
    REDACTED = "REDACTED"
    OMITTED = "OMITTED"
    SIZE_LIMIT_EXCEEDED = "SIZE_LIMIT_EXCEEDED"
    STREAMING = "STREAMING"
    DISABLED = "DISABLED"


class CostCalculationStatus(StrEnum):

    NOT_APPLICABLE = "NOT_APPLICABLE"
    PENDING = "PENDING"
    CALCULATED = "CALCULATED"
    PRICING_UNAVAILABLE = "PRICING_UNAVAILABLE"
    USAGE_UNAVAILABLE = "USAGE_UNAVAILABLE"
    FAILED = "FAILED"


class AuditDirection(StrEnum):

    INBOUND = "INBOUND"
    OUTBOUND = "OUTBOUND"


# =========================================================
# Base Audit Model
# =========================================================

class AuditModel(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
    )


# =========================================================
# HTTP Payload
# =========================================================

class HttpPayloadAudit(AuditModel):
    """
    Represents a sanitized HTTP request or response body.

    Raw credentials and unredacted payloads must never
    be assigned to this model.
    """

    content_type: str | None = None
    content_encoding: str | None = None

    capture_status: PayloadCaptureStatus = (
        PayloadCaptureStatus.EMPTY
    )

    original_size_bytes: int | None = Field(
        default=None,
        ge=0,
    )

    captured_size_bytes: int | None = Field(
        default=None,
        ge=0,
    )

    payload: Any = None

    redaction_applied: bool = False
    payload_omitted: bool = False

    omission_reason: str | None = None

    streaming: bool = False
    stream_complete: bool = False

    stream_event_count: int = Field(
        default=0,
        ge=0,
    )


# =========================================================
# HTTP Request
# =========================================================

class HttpRequestAudit(AuditModel):

    method: str
    url: str

    scheme: str | None = None
    host: str | None = None
    port: int | None = None
    path: str | None = None

    headers: dict[str, Any] = Field(
        default_factory=dict
    )

    body: HttpPayloadAudit = Field(
        default_factory=HttpPayloadAudit
    )


# =========================================================
# HTTP Response
# =========================================================

class HttpResponseAudit(AuditModel):

    status_code: int = Field(
        ge=100,
        le=599,
    )

    reason_phrase: str | None = None
    http_version: str | None = None

    headers: dict[str, Any] = Field(
        default_factory=dict
    )

    body: HttpPayloadAudit = Field(
        default_factory=HttpPayloadAudit
    )

    provider_request_id: str | None = None


# =========================================================
# HTTP Error
# =========================================================

class HttpErrorAudit(AuditModel):

    error_type: str
    error_message: str

    retryable: bool = False

    occurred_at: datetime = Field(
        default_factory=utc_now
    )


# =========================================================
# Claude / LLM Token Usage
# =========================================================

class LlmTokenUsage(AuditModel):
    """
    Provider-reported LLM token consumption.

    None represents an unavailable metric.
    Zero represents a reported zero-token count.
    """

    input_tokens: int | None = Field(
        default=None,
        ge=0,
    )

    output_tokens: int | None = Field(
        default=None,
        ge=0,
    )

    cache_creation_input_tokens: int | None = Field(
        default=None,
        ge=0,
    )

    cache_read_input_tokens: int | None = Field(
        default=None,
        ge=0,
    )

    cache_creation_5m_tokens: int | None = Field(
        default=None,
        ge=0,
    )

    cache_creation_1h_tokens: int | None = Field(
        default=None,
        ge=0,
    )

    reasoning_tokens: int | None = Field(
        default=None,
        ge=0,
    )

    server_tool_usage: dict[str, Any] = Field(
        default_factory=dict
    )

    provider_usage: dict[str, Any] = Field(
        default_factory=dict
    )

    usage_complete: bool = False

    @property
    def total_input_tokens(self) -> int | None:

        if self.input_tokens is None:
            return None

        return (
            self.input_tokens
            + (self.cache_creation_input_tokens or 0)
            + (self.cache_read_input_tokens or 0)
        )

    @property
    def total_tokens(self) -> int | None:

        total_input = self.total_input_tokens

        if total_input is None or self.output_tokens is None:
            return None

        return total_input + self.output_tokens


# =========================================================
# LLM Model Pricing Snapshot
# =========================================================

class LlmPricingSnapshot(AuditModel):
    """
    Historical pricing information used to calculate
    the estimated cost of a particular model invocation.

    All token prices are expressed per one million tokens.
    """

    pricing_id: str = Field(
        default_factory=generate_id
    )

    provider: str = "ANTHROPIC"
    model_id: str

    currency: str = "USD"
    pricing_unit_tokens: int = 1_000_000

    input_price_per_million: Decimal | None = Field(
        default=None,
        ge=0,
    )

    output_price_per_million: Decimal | None = Field(
        default=None,
        ge=0,
    )

    cache_write_5m_price_per_million: Decimal | None = Field(
        default=None,
        ge=0,
    )

    cache_write_1h_price_per_million: Decimal | None = Field(
        default=None,
        ge=0,
    )

    cache_read_price_per_million: Decimal | None = Field(
        default=None,
        ge=0,
    )

    service_tier: str | None = None
    pricing_source: str | None = None

    effective_at: datetime | None = None

    captured_at: datetime = Field(
        default_factory=utc_now
    )


# =========================================================
# LLM Cost Breakdown
# =========================================================

class LlmCostBreakdown(AuditModel):

    calculation_status: CostCalculationStatus = (
        CostCalculationStatus.PENDING
    )

    currency: str = "USD"

    input_cost: Decimal | None = Field(
        default=None,
        ge=0,
    )

    output_cost: Decimal | None = Field(
        default=None,
        ge=0,
    )

    cache_write_5m_cost: Decimal | None = Field(
        default=None,
        ge=0,
    )

    cache_write_1h_cost: Decimal | None = Field(
        default=None,
        ge=0,
    )

    cache_read_cost: Decimal | None = Field(
        default=None,
        ge=0,
    )

    server_tool_cost: Decimal | None = Field(
        default=None,
        ge=0,
    )

    estimated_total_cost: Decimal | None = Field(
        default=None,
        ge=0,
    )

    pricing_snapshot: LlmPricingSnapshot | None = None

    calculated_at: datetime | None = None

    calculation_message: str | None = None


# =========================================================
# LLM Invocation Details
# =========================================================

class LlmInvocationAudit(AuditModel):

    invocation_id: str = Field(
        default_factory=generate_id
    )

    provider: str = "ANTHROPIC"

    requested_model: str | None = None
    response_model: str | None = None

    provider_request_id: str | None = None
    provider_message_id: str | None = None

    stop_reason: str | None = None
    service_tier: str | None = None

    streaming: bool = False

    tool_use_count: int = Field(
        default=0,
        ge=0,
    )

    tool_names: list[str] = Field(
        default_factory=list
    )

    token_usage: LlmTokenUsage = Field(
        default_factory=LlmTokenUsage
    )

    cost: LlmCostBreakdown = Field(
        default_factory=LlmCostBreakdown
    )


# =========================================================
# MCP Protocol Details
# =========================================================

class McpInvocationAudit(AuditModel):

    invocation_id: str = Field(
        default_factory=generate_id
    )

    server_name: str | None = None
    protocol_version: str | None = None

    transport: str = "streamable-http"

    jsonrpc_version: str = "2.0"

    jsonrpc_request_id: str | int | None = None

    method: str | None = None
    tool_name: str | None = None

    session_id: str | None = None

    arguments: Any = None
    result: Any = None

    is_notification: bool = False
    is_error: bool = False

    error_code: int | None = None
    error_message: str | None = None


# =========================================================
# Complete HTTP Exchange Audit
# =========================================================

class HttpExchangeAudit(AuditModel):
    """
    Canonical audit record representing a single
    HTTP exchange or individual retry attempt.

    Independent of HTTPX, HTTPX2, MCP and Anthropic SDKs.
    """

    exchange_id: str = Field(
        default_factory=generate_id
    )

    schema_version: str = "1.0"

    # Execution and correlation

    execution_id: str | None = None
    parent_execution_id: str | None = None

    correlation_id: str | None = None
    conversation_id: str | None = None

    trace_id: str | None = None
    span_id: str | None = None
    parent_span_id: str | None = None

    parent_exchange_id: str | None = None

    # Authenticated actor

    actor_subject: str | None = None
    actor_name: str | None = None
    actor_type: str | None = None

    tenant_id: str | None = None

    # Application details

    source_application: str
    target_application: str | None = None

    direction: AuditDirection = (
        AuditDirection.OUTBOUND
    )

    exchange_type: HttpExchangeType = (
        HttpExchangeType.OTHER
    )

    # HTTP request and response

    request: HttpRequestAudit

    response: HttpResponseAudit | None = None
    error: HttpErrorAudit | None = None

    status: HttpExchangeStatus = (
        HttpExchangeStatus.STARTED
    )

    # Timing information

    started_at: datetime = Field(
        default_factory=utc_now
    )

    completed_at: datetime | None = None

    duration_ms: float | None = Field(
        default=None,
        ge=0,
    )

    time_to_first_byte_ms: float | None = Field(
        default=None,
        ge=0,
    )

    # Retry information

    retry_group_id: str | None = None

    attempt_number: int = Field(
        default=1,
        ge=1,
    )

    max_attempts: int | None = Field(
        default=None,
        ge=1,
    )

    # Specialized audit information

    llm: LlmInvocationAudit | None = None

    mcp: McpInvocationAudit | None = None

    # Additional sanitized metadata

    attributes: dict[str, Any] = Field(
        default_factory=dict
    )

    # -----------------------------------------------------
    # Exchange Completion
    # -----------------------------------------------------

    def complete(
        self,
        response: HttpResponseAudit,
        *,
        duration_ms: float | None = None,
    ) -> None:

        self.response = response
        self.completed_at = utc_now()

        if duration_ms is not None:
            self.duration_ms = max(0.0, duration_ms)
        else:
            self.duration_ms = max(
                0.0,
                (
                    self.completed_at - self.started_at
                ).total_seconds() * 1000,
            )

        if 200 <= response.status_code < 400:

            self.status = HttpExchangeStatus.SUCCESS

        elif 400 <= response.status_code < 500:

            self.status = HttpExchangeStatus.CLIENT_ERROR

        elif response.status_code >= 500:

            self.status = HttpExchangeStatus.SERVER_ERROR

        else:

            self.status = HttpExchangeStatus.FAILED

    # -----------------------------------------------------
    # Exchange Failure
    # -----------------------------------------------------

    def fail(
        self,
        error: HttpErrorAudit,
        status: HttpExchangeStatus = (
            HttpExchangeStatus.FAILED
        ),
        *,
        duration_ms: float | None = None,
    ) -> None:

        self.error = error
        self.status = status
        self.completed_at = utc_now()

        if duration_ms is not None:

            self.duration_ms = max(0.0, duration_ms)

        else:

            self.duration_ms = max(
                0.0,
                (
                    self.completed_at - self.started_at
                ).total_seconds() * 1000,
            )

    # -----------------------------------------------------
    # Dashboard Convenience Properties
    # -----------------------------------------------------

    @property
    def http_status_code(self) -> int | None:

        if self.response is None:
            return None

        return self.response.status_code

    @property
    def total_input_tokens(self) -> int | None:

        if self.llm is None:
            return None

        return self.llm.token_usage.total_input_tokens

    @property
    def total_output_tokens(self) -> int | None:

        if self.llm is None:
            return None

        return self.llm.token_usage.output_tokens

    @property
    def total_tokens(self) -> int | None:

        if self.llm is None:
            return None

        return self.llm.token_usage.total_tokens

    @property
    def estimated_cost_usd(self) -> Decimal | None:

        if self.llm is None:
            return None

        if self.llm.cost.currency != "USD":
            return None

        return self.llm.cost.estimated_total_cost

    # -----------------------------------------------------
    # Audit Serialization
    # -----------------------------------------------------

    def to_audit_dict(self) -> dict[str, Any]:

        return self.model_dump(mode="json")

    def to_audit_json(
        self,
        indent: int = 4,
    ) -> str:

        return self.model_dump_json(
            indent=indent
        )

    def to_summary_dict(self) -> dict[str, Any]:
        """
        Compact representation for the AI Operations
        Dashboard HTTP exchange listing.
        """

        cost = self.estimated_cost_usd

        return {
            "exchange_id": self.exchange_id,
            "execution_id": self.execution_id,
            "correlation_id": self.correlation_id,
            "actor_name": self.actor_name,
            "source_application": self.source_application,
            "target_application": self.target_application,
            "exchange_type": self.exchange_type.value,
            "direction": self.direction.value,
            "method": self.request.method,
            "url": self.request.url,
            "http_status": self.http_status_code,
            "status": self.status.value,
            "duration_ms": self.duration_ms,
            "attempt_number": self.attempt_number,
            "input_tokens": self.total_input_tokens,
            "output_tokens": self.total_output_tokens,
            "total_tokens": self.total_tokens,
            "estimated_cost_usd": (
                str(cost) if cost is not None else None
            ),
            "started_at": self.started_at.isoformat(),
            "completed_at": (
                self.completed_at.isoformat()
                if self.completed_at
                else None
            ),
        }