import json
import logging
import time

from collections.abc import Mapping
from dataclasses import dataclass
from threading import RLock
from typing import Any
from urllib.parse import urlsplit

from opentelemetry import trace

from rollingstone_common.configuration import (
    PlatformSettings,
    get_settings,
)

from rollingstone_common.execution_context import (
    get_execution_context,
)

from rollingstone_http.payload_redactor import (
    PayloadRedactor,
    REDACTED,
    TRUNCATED,
)

from rollingstone_http.audit_models import (
    AuditDirection,
    CostCalculationStatus,
    HttpErrorAudit,
    HttpExchangeAudit,
    HttpExchangeStatus,
    HttpExchangeType,
    HttpPayloadAudit,
    HttpRequestAudit,
    HttpResponseAudit,
    LlmInvocationAudit,
    LlmTokenUsage,
    McpInvocationAudit,
    PayloadCaptureStatus,
)

from rollingstone_governance.event_publisher import (
    AuditEventPublisher,
    AuditPublishResult,
)


logger = logging.getLogger(__name__)


# =========================================================
# HTTP Audit Lifecycle Handle
# =========================================================

@dataclass(slots=True)
class AuditHandle:
    """
    Tracks an individual HTTP exchange from initiation
    until completion or failure.
    """

    exchange: HttpExchangeAudit

    started_ns: int

    finalized: bool = False

    headers_received_ns: int | None = None

    publish_result: AuditPublishResult | None = None

    def elapsed_ms(self) -> float:

        return round(
            (time.perf_counter_ns() - self.started_ns)
            / 1_000_000,
            3,
        )


# =========================================================
# Shared HTTP Audit Engine
# =========================================================

class HttpAuditEngine:
    """
    HTTP-library-independent audit engine.

    Responsibilities:

    - Request and response sanitization
    - Execution context association
    - HTTP exchange lifecycle management
    - Latency measurement
    - HTTP error classification
    - MCP JSON-RPC metadata extraction
    - Claude token usage extraction
    - Audit event publishing

    This class does not execute HTTP requests.
    """

    def __init__(
        self,
        publisher: AuditEventPublisher,
        settings: PlatformSettings | None = None,
        redactor: PayloadRedactor | None = None,
    ) -> None:

        self.settings = settings or get_settings()

        self.redactor = redactor or PayloadRedactor()

        self.publisher = publisher

        self._lock = RLock()

    # =====================================================
    # Header Utilities
    # =====================================================

    @staticmethod
    def _get_header(
        headers: Mapping[str, Any],
        name: str,
    ) -> str | None:

        for key, value in headers.items():

            if key.lower() == name.lower():

                return str(value)

        return None

    # =====================================================
    # HTTP Exchange Classification
    # =====================================================

    @staticmethod
    def _endpoint_matches(
        url: str,
        base_url: str,
        *,
        exact_path: bool = False,
    ) -> bool:

        try:

            target = urlsplit(url)
            configured = urlsplit(base_url)

            def origin(parsed):

                scheme = parsed.scheme.lower()

                hostname = parsed.hostname

                if hostname in (
                    "localhost",
                    "127.0.0.1",
                    "::1",
                ):

                    hostname = "localhost"

                default_port = (
                    443 if scheme == "https" else 80
                )

                port = (
                    parsed.port
                    if parsed.port is not None
                    else default_port
                )

                return (
                    scheme,
                    hostname,
                    port,
                )

            if origin(target) != origin(configured):
                return False

            base_path = configured.path.rstrip("/")
            target_path = target.path.rstrip("/")

            if exact_path:
                return target_path == base_path

            return (
                not base_path
                or target_path == base_path
                or target_path.startswith(base_path + "/")
            )

        except (ValueError, TypeError):

            return False

    def classify_exchange(
        self,
        url: str,
    ) -> tuple[HttpExchangeType, str]:

        settings = self.settings

        if self._endpoint_matches(
            url,
            settings.anthropic_base_url,
        ):

            return (
                HttpExchangeType.LLM,
                "anthropic-claude",
            )

        if self._endpoint_matches(
            url,
            settings.keycloak_base_url,
        ):

            path = urlsplit(url).path

            if (
                "/.well-known/" in path
                or path.endswith("/certs")
                or path.endswith("/userinfo")
            ):

                return (
                    HttpExchangeType.OIDC,
                    "keycloak",
                )

            return (
                HttpExchangeType.OAUTH2,
                "keycloak",
            )

        mcp_endpoints = {

            settings.supplier_mcp_url:
                "supplier-mcp",

            settings.inventory_mcp_url:
                "inventory-mcp",

            settings.procurement_mcp_url:
                "procurement-mcp",

            settings.receiving_mcp_url:
                "receiving-mcp",
        }

        for endpoint, application in mcp_endpoints.items():

            if self._endpoint_matches(url, endpoint):

                return (
                    HttpExchangeType.MCP,
                    application,
                )

        rest_endpoints = {

            settings.supplier_api_url:
                "supplier-reference-service",

            settings.inventory_api_url:
                "inventory-service",

            settings.procurement_api_url:
                "procurement-service",

            settings.receiving_api_url:
                "receiving-service",
        }

        for endpoint, application in rest_endpoints.items():

            if self._endpoint_matches(url, endpoint):

                return (
                    HttpExchangeType.REST_API,
                    application,
                )

        if self._endpoint_matches(
            url,
            settings.governance_api_url,
        ):

            return (
                HttpExchangeType.GOVERNANCE,
                "ai-governance-service",
            )

        try:

            hostname = urlsplit(url).hostname

        except ValueError:

            hostname = None

        return (
            HttpExchangeType.OTHER,
            self.redactor.redact_text(
                hostname or "unknown-service"
            ),
        )

    # =====================================================
    # Payload Capture
    # =====================================================

    @staticmethod
    def _contains_redaction(payload: Any) -> bool:

        if isinstance(payload, str):

            return REDACTED in payload

        if isinstance(payload, dict):

            return any(
                HttpAuditEngine._contains_redaction(key)
                or HttpAuditEngine._contains_redaction(value)
                for key, value in payload.items()
            )

        if isinstance(payload, (list, tuple)):

            return any(
                HttpAuditEngine._contains_redaction(item)
                for item in payload
            )

        return False

    def capture_payload(
        self,
        payload: bytes | str | None,
        *,
        content_type: str | None = None,
        content_encoding: str | None = None,
        enabled: bool = True,
    ) -> HttpPayloadAudit:

        media_type = (
            content_type or "application/octet-stream"
        )

        safe_content_type = (
            self.redactor.redact_text(media_type)
        )

        safe_encoding = (
            self.redactor.redact_text(content_encoding)
            if content_encoding
            else None
        )

        if isinstance(payload, str):

            original_size = len(
                payload.encode("utf-8")
            )

        elif isinstance(payload, bytes):

            original_size = len(payload)

        else:

            original_size = None

        if not enabled:

            return HttpPayloadAudit(
                content_type=safe_content_type,
                content_encoding=safe_encoding,
                capture_status=PayloadCaptureStatus.DISABLED,
                original_size_bytes=original_size,
                payload_omitted=True,
                omission_reason="Payload capture disabled",
            )

        if payload is None or payload in (b"", ""):

            return HttpPayloadAudit(
                content_type=safe_content_type,
                content_encoding=safe_encoding,
                capture_status=PayloadCaptureStatus.EMPTY,
                original_size_bytes=original_size,
                captured_size_bytes=0,
            )

        if (
            media_type.split(";")[0].strip().lower()
            == "text/event-stream"
        ):

            return HttpPayloadAudit(
                content_type=safe_content_type,
                content_encoding=safe_encoding,
                capture_status=PayloadCaptureStatus.STREAMING,
                original_size_bytes=original_size,
                payload_omitted=True,
                streaming=True,
                omission_reason=(
                    "Streaming event capture required"
                ),
            )

        sanitized = self.redactor.redact_payload(
            payload,
            media_type,
        )

        if (
            isinstance(sanitized, dict)
            and sanitized.get("_payload_omitted") is True
        ):

            size_exceeded = (
                sanitized.get("_audit_status") == TRUNCATED
            )

            return HttpPayloadAudit(
                content_type=safe_content_type,
                content_encoding=safe_encoding,
                capture_status=(
                    PayloadCaptureStatus.SIZE_LIMIT_EXCEEDED
                    if size_exceeded
                    else PayloadCaptureStatus.OMITTED
                ),
                original_size_bytes=original_size,
                captured_size_bytes=0,
                payload_omitted=True,
                omission_reason=(
                    sanitized.get("_reason")
                    or sanitized.get("_audit_status")
                ),
            )

        redaction_applied = self._contains_redaction(
            sanitized
        )

        captured_size = len(
            json.dumps(
                sanitized,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        )

        return HttpPayloadAudit(
            content_type=safe_content_type,
            content_encoding=safe_encoding,
            capture_status=(
                PayloadCaptureStatus.REDACTED
                if redaction_applied
                else PayloadCaptureStatus.CAPTURED
            ),
            original_size_bytes=original_size,
            captured_size_bytes=captured_size,
            payload=sanitized,
            redaction_applied=redaction_applied,
        )

    # =====================================================
    # Execution and Trace Context
    # =====================================================

    def _get_execution_metadata(self) -> dict[str, Any]:

        context = get_execution_context()

        if context is None:

            return {
                "source_application": (
                    self.settings.application_name
                )
            }

        return {

            "execution_id": context.execution_id,

            "parent_execution_id":
                context.parent_execution_id,

            "correlation_id": context.correlation_id,

            "conversation_id": context.conversation_id,

            "actor_subject": context.actor_subject,

            "actor_name": context.actor_name,

            "actor_type": context.actor_type.value,

            "tenant_id": context.tenant_id,

            "source_application": context.application_name,
        }

    def _get_trace_metadata(self) -> dict[str, str]:

        if not self.settings.tracing_enabled:

            return {}

        current_span = trace.get_current_span()

        span_context = current_span.get_span_context()

        if not span_context.is_valid:

            return {}

        return {

            "trace_id": format(
                span_context.trace_id,
                "032x",
            ),

            "span_id": format(
                span_context.span_id,
                "016x",
            ),
        }

    # =====================================================
    # Begin HTTP Exchange
    # =====================================================

    def begin_exchange(
        self,
        *,
        method: str,
        url: str,
        headers: Mapping[str, Any] | None = None,
        payload: bytes | str | None = None,
        direction: AuditDirection = AuditDirection.OUTBOUND,
        exchange_type: HttpExchangeType | None = None,
        target_application: str | None = None,
        retry_group_id: str | None = None,
        attempt_number: int = 1,
        max_attempts: int | None = None,
        parent_exchange_id: str | None = None,
    ) -> AuditHandle:

        started_ns = time.perf_counter_ns()

        headers = headers or {}

        detected_type, detected_target = (
            self.classify_exchange(url)
        )

        actual_type = exchange_type or detected_type

        actual_target = (
            target_application or detected_target
        )

        safe_url = self.redactor.redact_url(url)

        parsed_url = urlsplit(
            safe_url
            if not safe_url.startswith("[")
            else ""
        )

        try:

            safe_port = parsed_url.port

        except ValueError:

            safe_port = None

        metadata = self._get_execution_metadata()

        trace_metadata = self._get_trace_metadata()

        safe_headers = (

            self.redactor.redact_headers(headers)

            if self.settings.audit_request_headers

            else {}
        )

        capture_request = (

            self.settings.http_audit_enabled

            and self.settings.audit_request_payload
        )

        if actual_type == HttpExchangeType.LLM:

            capture_request = (

                capture_request

                and self.settings.audit_llm_requests
            )

        request_body = self.capture_payload(

            payload,

            content_type=self._get_header(
                headers,
                "content-type",
            ),

            content_encoding=self._get_header(
                headers,
                "content-encoding",
            ),

            enabled=capture_request,
        )

        exchange = HttpExchangeAudit(

            **metadata,

            **trace_metadata,

            direction=direction,

            exchange_type=actual_type,

            target_application=actual_target,

            retry_group_id=retry_group_id,

            attempt_number=attempt_number,

            max_attempts=max_attempts,

            parent_exchange_id=parent_exchange_id,

            request=HttpRequestAudit(

                method=method.upper(),

                url=safe_url,

                scheme=parsed_url.scheme or None,

                host=parsed_url.hostname,

                port=safe_port,

                path=parsed_url.path or None,

                headers=safe_headers,

                body=request_body,
            ),
        )

        if self.settings.http_audit_enabled:

            if actual_type == HttpExchangeType.LLM:

                self._extract_llm_request(exchange)

            if actual_type == HttpExchangeType.MCP:

                self._extract_mcp_request(exchange)

        return AuditHandle(

            exchange=exchange,

            started_ns=started_ns,
        )

    # =====================================================
    # Response Header Timing
    # =====================================================

    def mark_response_headers(
        self,
        handle: AuditHandle,
    ) -> None:

        if handle.headers_received_ns is None:

            handle.headers_received_ns = (
                time.perf_counter_ns()
            )

            handle.exchange.time_to_first_byte_ms = round(

                (
                    handle.headers_received_ns
                    - handle.started_ns
                ) / 1_000_000,

                3,
            )

    # =====================================================
    # Complete HTTP Exchange
    # =====================================================

    def complete_exchange(
        self,
        handle: AuditHandle,
        *,
        status_code: int,
        headers: Mapping[str, Any] | None = None,
        payload: bytes | str | None = None,
        http_version: str | None = None,
        reason_phrase: str | None = None,
    ) -> HttpExchangeAudit:

        with self._lock:

            if handle.finalized:

                return handle.exchange

            elapsed = handle.elapsed_ms()

            headers = headers or {}

            exchange = handle.exchange

            safe_headers = (

                self.redactor.redact_headers(headers)

                if self.settings.audit_response_headers

                else {}
            )

            capture_response = (

                self.settings.http_audit_enabled

                and self.settings.audit_response_payload
            )

            if exchange.exchange_type == HttpExchangeType.LLM:

                capture_response = (

                    capture_response

                    and self.settings.audit_llm_responses
                )

            response_body = self.capture_payload(

                payload,

                content_type=self._get_header(
                    headers,
                    "content-type",
                ),

                content_encoding=self._get_header(
                    headers,
                    "content-encoding",
                ),

                enabled=capture_response,
            )

            request_id = (

                self._get_header(
                    headers,
                    "request-id",
                )

                or self._get_header(
                    headers,
                    "x-request-id",
                )
            )

            response = HttpResponseAudit(

                status_code=status_code,

                reason_phrase=(
                    self.redactor.redact_text(reason_phrase)
                    if reason_phrase
                    else None
                ),

                http_version=http_version,

                headers=safe_headers,

                body=response_body,

                provider_request_id=(
                    self.redactor.redact_text(request_id)
                    if request_id
                    else None
                ),
            )

            exchange.complete(
                response,
                duration_ms=elapsed,
            )

            if self.settings.http_audit_enabled:

                if exchange.exchange_type == HttpExchangeType.LLM:

                    self._extract_llm_response(
                        exchange,
                        payload,
                        self._get_header(
                            headers,
                            "content-type",
                        ),
                    )

                if exchange.exchange_type == HttpExchangeType.MCP:

                    self._extract_mcp_response(exchange)

            handle.finalized = True

            self._publish(handle)

            return exchange

    # =====================================================
    # HTTP Error Classification
    # =====================================================

    @staticmethod
    def classify_error(
        error: BaseException,
    ) -> tuple[HttpExchangeStatus, bool]:

        error_names = {

            cls.__name__.lower()

            for cls in type(error).__mro__
        }

        if any(
            "cancelled" in name
            for name in error_names
        ):

            return (
                HttpExchangeStatus.CANCELLED,
                False,
            )

        if any(
            "timeout" in name
            for name in error_names
        ):

            return (
                HttpExchangeStatus.TIMEOUT,
                True,
            )

        connection_errors = {

            "connecterror",
            "connectionerror",
            "connectionrefusederror",
            "connectionreseterror",
            "networkerror",
            "readerror",
            "writeerror",
            "remoteprotocolerror",
        }

        if error_names.intersection(connection_errors):

            return (
                HttpExchangeStatus.CONNECTION_ERROR,
                True,
            )

        return (
            HttpExchangeStatus.FAILED,
            False,
        )

    # =====================================================
    # Failed HTTP Exchange
    # =====================================================

    def fail_exchange(
        self,
        handle: AuditHandle,
        error: BaseException,
    ) -> HttpExchangeAudit:

        with self._lock:

            if handle.finalized:

                return handle.exchange

            status, retryable = self.classify_error(error)

            exchange = handle.exchange

            exchange.fail(

                HttpErrorAudit(

                    error_type=type(error).__name__,

                    error_message=self.redactor.redact_error(
                        str(error)
                    ),

                    retryable=retryable,
                ),

                status=status,

                duration_ms=handle.elapsed_ms(),
            )

            handle.finalized = True

            if self.settings.audit_http_errors:

                self._publish(handle)

            return exchange

    # =====================================================
    # Claude Request Metadata
    # =====================================================

    def _extract_llm_request(
        self,
        exchange: HttpExchangeAudit,
    ) -> None:

        payload = exchange.request.body.payload

        invocation = LlmInvocationAudit()

        if not self.settings.audit_llm_cost:

            invocation.cost.calculation_status = (
                CostCalculationStatus.NOT_APPLICABLE
            )

        if isinstance(payload, dict):

            model = payload.get("model")

            if isinstance(model, str):

                invocation.requested_model = model

            invocation.streaming = (

                payload.get("stream") is True
            )

        exchange.llm = invocation

    # =====================================================
    # Claude Response Metadata and Token Usage
    # =====================================================

    def _extract_llm_response(
        self,
        exchange: HttpExchangeAudit,
        raw_payload: bytes | str | None,
        content_type: str | None,
    ) -> None:

        if exchange.llm is None:

            exchange.llm = LlmInvocationAudit()

        invocation = exchange.llm

        response = exchange.response

        if response is None:

            return

        invocation.provider_request_id = (

            response.provider_request_id
        )

        invocation.streaming = (

            invocation.streaming

            or response.body.streaming
        )

        payload = response.body.payload

        # Token accounting remains independent of whether
        # response body persistence is enabled.

        if (
            not isinstance(payload, dict)
            and raw_payload is not None
            and self.settings.audit_llm_token_usage
            and content_type
            and (
                content_type.split(";")[0].strip()
                == "application/json"
            )
        ):

            try:

                size = (

                    len(raw_payload)

                    if isinstance(raw_payload, bytes)

                    else len(raw_payload.encode("utf-8"))
                )

                if size <= self.redactor.max_payload_bytes:

                    decoded = json.loads(raw_payload)

                    payload = self.redactor.redact_json(
                        decoded
                    )

            except (
                ValueError,
                TypeError,
                UnicodeError,
                RecursionError,
            ):

                payload = None

        if not isinstance(payload, dict):

            if self.settings.audit_llm_cost:

                invocation.cost.calculation_status = (

                    CostCalculationStatus.PENDING

                    if invocation.streaming

                    else CostCalculationStatus.USAGE_UNAVAILABLE
                )

            return

        def string_value(key):

            value = payload.get(key)

            return value if isinstance(value, str) else None

        invocation.response_model = string_value("model")

        invocation.provider_message_id = string_value("id")

        invocation.stop_reason = string_value("stop_reason")

        content = payload.get("content")

        if isinstance(content, list):

            tool_blocks = [

                block

                for block in content

                if isinstance(block, dict)

                and block.get("type") in {

                    "tool_use",
                    "server_tool_use",
                }
            ]

            invocation.tool_use_count = len(tool_blocks)

            invocation.tool_names = [

                block["name"]

                for block in tool_blocks

                if isinstance(block.get("name"), str)
            ]

        usage = payload.get("usage")

        if not self.settings.audit_llm_token_usage:

            return

        if not isinstance(usage, dict):

            if self.settings.audit_llm_cost:

                invocation.cost.calculation_status = (
                    CostCalculationStatus.USAGE_UNAVAILABLE
                )

            return

        def token_value(
            source: dict,
            key: str,
        ) -> int | None:

            value = source.get(key)

            if (
                type(value) is int
                and value >= 0
            ):

                return value

            return None

        cache_creation = usage.get("cache_creation")

        if not isinstance(cache_creation, dict):

            cache_creation = {}

        server_tool_usage = usage.get("server_tool_use")

        input_tokens = token_value(
            usage,
            "input_tokens",
        )

        output_tokens = token_value(
            usage,
            "output_tokens",
        )

        invocation.token_usage = LlmTokenUsage(

            input_tokens=input_tokens,

            output_tokens=output_tokens,

            cache_creation_input_tokens=token_value(
                usage,
                "cache_creation_input_tokens",
            ),

            cache_read_input_tokens=token_value(
                usage,
                "cache_read_input_tokens",
            ),

            cache_creation_5m_tokens=token_value(
                cache_creation,
                "ephemeral_5m_input_tokens",
            ),

            cache_creation_1h_tokens=token_value(
                cache_creation,
                "ephemeral_1h_input_tokens",
            ),

            reasoning_tokens=token_value(
                usage,
                "reasoning_tokens",
            ),

            server_tool_usage=(

                server_tool_usage

                if isinstance(server_tool_usage, dict)

                else {}
            ),

            provider_usage=self.redactor.redact_json(
                usage
            ),

            usage_complete=(

                not invocation.streaming

                and input_tokens is not None

                and output_tokens is not None
            ),
        )

        service_tier = usage.get("service_tier")

        if isinstance(service_tier, str):

            invocation.service_tier = service_tier

        if self.settings.audit_llm_cost:

            invocation.cost.calculation_status = (

                CostCalculationStatus.PENDING

                if invocation.token_usage.usage_complete

                else CostCalculationStatus.USAGE_UNAVAILABLE
            )

    # =====================================================
    # MCP JSON-RPC Request Metadata
    # =====================================================

    def _extract_mcp_request(
        self,
        exchange: HttpExchangeAudit,
    ) -> None:

        if not self.settings.audit_mcp_protocol_messages:

            return

        payload = exchange.request.body.payload

        invocation = McpInvocationAudit(

            server_name=exchange.target_application,

            protocol_version=self._get_header(
                exchange.request.headers,
                "mcp-protocol-version",
            ),
        )

        if isinstance(payload, dict):

            request_id = payload.get("id")

            if type(request_id) in (str, int):

                invocation.jsonrpc_request_id = request_id

            method = payload.get("method")

            if isinstance(method, str):

                invocation.method = method

            version = payload.get("jsonrpc")

            if isinstance(version, str):

                invocation.jsonrpc_version = version

            invocation.is_notification = (

                "id" not in payload

                and isinstance(method, str)
            )

            params = payload.get("params")

            if isinstance(params, dict):

                protocol_version = params.get(
                    "protocolVersion"
                )

                if isinstance(protocol_version, str):

                    invocation.protocol_version = (
                        protocol_version
                    )

                tool_name = params.get("name")

                if isinstance(tool_name, str):

                    invocation.tool_name = tool_name

                if self.settings.audit_mcp_tool_arguments:

                    invocation.arguments = (

                        self.redactor.redact_json(
                            params.get("arguments")
                        )
                    )

        exchange.mcp = invocation

    # =====================================================
    # MCP JSON-RPC Response Metadata
    # =====================================================

    def _extract_mcp_response(
        self,
        exchange: HttpExchangeAudit,
    ) -> None:

        if not self.settings.audit_mcp_protocol_messages:

            return

        if exchange.mcp is None:

            return

        if exchange.response is None:

            return

        invocation = exchange.mcp

        payload = exchange.response.body.payload

        if not isinstance(payload, dict):

            return

        error = payload.get("error")

        if isinstance(error, dict):

            invocation.is_error = True

            code = error.get("code")

            if type(code) is int:

                invocation.error_code = code

            message = error.get("message")

            if isinstance(message, str):

                invocation.error_message = (

                    self.redactor.redact_text(message)
                )

        result = payload.get("result")

        if isinstance(result, dict):

            if result.get("isError") is True:

                invocation.is_error = True

            protocol_version = result.get(
                "protocolVersion"
            )

            if isinstance(protocol_version, str):

                invocation.protocol_version = (
                    protocol_version
                )

        if self.settings.audit_mcp_tool_results:

            invocation.result = self.redactor.redact_json(
                result
            )

    # =====================================================
    # Audit Publishing
    # =====================================================

    def _publish(
        self,
        handle: AuditHandle,
    ) -> None:

        if not self.settings.http_audit_enabled:

            return

        try:

            handle.publish_result = (

                self.publisher.publish(
                    handle.exchange
                )
            )

        except Exception as error:

            # Never include raw exception details in logs.

            logger.error(

                "HTTP audit delivery failed: "
                "exchange_id=%s error_type=%s",

                handle.exchange.exchange_id,

                type(error).__name__,
            )

            if self.publisher.fail_on_error:

                raise