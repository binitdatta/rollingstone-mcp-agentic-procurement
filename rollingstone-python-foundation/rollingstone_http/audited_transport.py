import logging

from collections.abc import Mapping
from typing import Any

import httpx
import httpx2

from rollingstone_common.configuration import get_settings

from rollingstone_http.audit_engine import (
    AuditHandle,
    HttpAuditEngine,
)

from rollingstone_http.audit_models import (
    HttpExchangeStatus,
    PayloadCaptureStatus,
)


logger = logging.getLogger(__name__)


# =========================================================
# Transport Audit Utilities
# =========================================================

def extract_headers(headers) -> dict[str, Any]:
    """
    Preserve repeated HTTP headers without discarding values.
    """

    result = {}

    for name, value in headers.multi_items():

        if name not in result:

            result[name] = value

        elif isinstance(result[name], list):

            result[name].append(value)

        else:

            result[name] = [
                result[name],
                value,
            ]

    return result


def get_header(
    headers: Mapping[str, Any],
    name: str,
) -> str | None:

    for key, value in headers.items():

        if key.lower() == name.lower():

            if isinstance(value, list):
                return ", ".join(str(item) for item in value)

            return str(value)

    return None


def get_request_content(request) -> bytes | None:
    """
    Capture an already-buffered request without consuming
    an application-owned request stream.
    """

    try:

        return request.content

    except Exception:

        return None


def get_http_version(response) -> str | None:

    value = response.extensions.get("http_version")

    if isinstance(value, bytes):

        return value.decode(
            "ascii",
            errors="replace",
        )

    if isinstance(value, str):

        return value

    return None


def get_reason_phrase(response) -> str | None:

    value = response.extensions.get("reason_phrase")

    if isinstance(value, bytes):

        return value.decode(
            "ascii",
            errors="replace",
        )

    if isinstance(value, str):

        return value

    return None


def create_audit_handle(
    engine: HttpAuditEngine,
    request,
) -> AuditHandle:

    request_content = get_request_content(request)

    handle = engine.begin_exchange(

        method=request.method,

        url=str(request.url),

        headers=extract_headers(request.headers),

        payload=request_content,
    )

    if request_content is None:

        body = handle.exchange.request.body

        body.capture_status = (
            PayloadCaptureStatus.OMITTED
        )

        body.payload_omitted = True

        body.omission_reason = (
            "Unbuffered request stream not captured"
        )

    return handle


# =========================================================
# Bounded Response Capture
# =========================================================

class BoundedResponseCapture:
    """
    Observe response bytes as the application consumes them.

    Never buffer more than the configured audit payload limit.
    Never modify bytes returned to the caller.
    """

    def __init__(
        self,
        engine: HttpAuditEngine,
        handle: AuditHandle,
        response,
    ) -> None:

        self.engine = engine
        self.handle = handle
        self.response = response

        self.headers = extract_headers(
            response.headers
        )

        self.content_type = get_header(
            self.headers,
            "content-type",
        )

        self.content_encoding = get_header(
            self.headers,
            "content-encoding",
        )

        self.max_payload_bytes = (
            engine.redactor.max_payload_bytes
        )

        self.buffer = bytearray()

        self.total_bytes = 0

        self.limit_exceeded = False

        self.finalized = False

        self.stream_complete = False

        self.is_event_stream = (

            self.content_type is not None

            and self.content_type.split(";")[0]
            .strip()
            .lower() == "text/event-stream"
        )

        self.is_encoded = (

            self.content_encoding is not None

            and self.content_encoding.lower().strip()
            not in ("", "identity")
        )

    # -----------------------------------------------------
    # Observe Response Bytes
    # -----------------------------------------------------

    def observe(
        self,
        chunk: bytes,
    ) -> None:

        self.total_bytes += len(chunk)

        if self.is_event_stream:
            return

        if self.is_encoded:
            return

        if self.limit_exceeded:
            return

        if (
            len(self.buffer) + len(chunk)
            > self.max_payload_bytes
        ):

            self.limit_exceeded = True

            self.buffer.clear()

            return

        self.buffer.extend(chunk)

    # -----------------------------------------------------
    # Complete Response Audit
    # -----------------------------------------------------

    def complete(self) -> None:

        if self.finalized:
            return

        self.finalized = True

        self.stream_complete = True

        exchange = self.handle.exchange

        exchange.attributes.update({

            "response_wire_bytes": self.total_bytes,

            "response_stream_complete": True,

            "response_capture_limit_exceeded":
                self.limit_exceeded,

            "response_content_encoded":
                self.is_encoded,

            "response_is_event_stream":
                self.is_event_stream,
        })

        if self.limit_exceeded:

            exchange.attributes[
                "response_capture_omission_reason"
            ] = "Payload size limit exceeded"

            payload = None

        elif self.is_encoded:

            exchange.attributes[
                "response_capture_omission_reason"
            ] = "Encoded response requires decoding"

            payload = None

        elif self.is_event_stream:

            exchange.attributes[
                "response_capture_omission_reason"
            ] = "SSE event parsing not yet implemented"

            payload = b"data: {}\n\n"

        else:

            payload = bytes(self.buffer)

        try:

            self.engine.complete_exchange(

                self.handle,

                status_code=self.response.status_code,

                headers=self.headers,

                payload=payload,

                http_version=get_http_version(
                    self.response
                ),

                reason_phrase=get_reason_phrase(
                    self.response
                ),
            )

        finally:

            self.buffer.clear()

    # -----------------------------------------------------
    # Failed Response Stream
    # -----------------------------------------------------

    def fail(
        self,
        error: BaseException,
    ) -> None:

        if self.finalized:
            return

        self.finalized = True

        exchange = self.handle.exchange

        exchange.attributes.update({

            "response_wire_bytes": self.total_bytes,

            "response_stream_complete": False,

            "response_status_code":
                self.response.status_code,
        })

        try:

            self.engine.fail_exchange(
                self.handle,
                error,
            )

        finally:

            self.buffer.clear()

    # -----------------------------------------------------
    # Response Closed Before Complete Consumption
    # -----------------------------------------------------

    def close_incomplete(self) -> None:

        if self.finalized:
            return

        self.finalized = True

        exchange = self.handle.exchange

        exchange.attributes.update({

            "response_wire_bytes": self.total_bytes,

            "response_stream_complete": False,

            "response_closed_early": True,

            "response_status_code":
                self.response.status_code,
        })

        try:

            self.engine.fail_exchange(

                self.handle,

                ResponseStreamClosed(
                    "Response stream closed before "
                    "complete consumption"
                ),
            )

        finally:

            self.buffer.clear()


class ResponseStreamClosed(RuntimeError):
    """
    Response stream was closed without being fully consumed.
    """


# =========================================================
# Library-Specific Transport Factory
# =========================================================

def build_transport_classes(http_library):
    """
    Generate compatible transports for the supplied library.

    HTTPX and HTTPX2 require their own transport and byte-stream
    subclasses even though the interfaces are compatible.
    """

    # =====================================================
    # Synchronous Response Stream
    # =====================================================

    class AuditedSyncStream(
        http_library.SyncByteStream
    ):

        def __init__(
            self,
            stream,
            capture: BoundedResponseCapture,
        ) -> None:

            self._stream = stream

            self._capture = capture

        def __iter__(self):

            try:

                for chunk in self._stream:

                    self._capture.observe(chunk)

                    yield chunk

            except GeneratorExit:

                self._capture.close_incomplete()

                raise

            except BaseException as error:

                try:

                    self._capture.fail(error)

                except Exception:

                    logger.error(
                        "Audit failure while recording "
                        "a synchronous stream error"
                    )

                raise

            else:

                self._capture.complete()

        def close(self) -> None:

            try:

                self._stream.close()

            except BaseException as error:

                try:

                    self._capture.fail(error)

                except Exception:

                    logger.error(
                        "Audit failure while closing "
                        "a synchronous response stream"
                    )

                raise

            else:

                self._capture.close_incomplete()

    # =====================================================
    # Asynchronous Response Stream
    # =====================================================

    class AuditedAsyncStream(
        http_library.AsyncByteStream
    ):

        def __init__(
            self,
            stream,
            capture: BoundedResponseCapture,
        ) -> None:

            self._stream = stream

            self._capture = capture

        async def __aiter__(self):

            try:

                async for chunk in self._stream:

                    self._capture.observe(chunk)

                    yield chunk

            except GeneratorExit:

                self._capture.close_incomplete()

                raise

            except BaseException as error:

                try:

                    self._capture.fail(error)

                except Exception:

                    logger.error(
                        "Audit failure while recording "
                        "an asynchronous stream error"
                    )

                raise

            else:

                self._capture.complete()

        async def aclose(self) -> None:

            try:

                await self._stream.aclose()

            except BaseException as error:

                try:

                    self._capture.fail(error)

                except Exception:

                    logger.error(
                        "Audit failure while closing "
                        "an asynchronous response stream"
                    )

                raise

            else:

                self._capture.close_incomplete()

    # =====================================================
    # Synchronous HTTP Transport
    # =====================================================

    class AuditedSyncTransport(
        http_library.BaseTransport
    ):

        def __init__(
            self,
            engine: HttpAuditEngine,
            transport=None,
        ) -> None:

            self.engine = engine

            self.transport = (

                transport

                if transport is not None

                else http_library.HTTPTransport(
                    retries=0
                )
            )

        def handle_request(
            self,
            request,
        ):

            if not self.engine.settings.http_audit_enabled:

                return self.transport.handle_request(
                    request
                )

            handle = create_audit_handle(
                self.engine,
                request,
            )

            try:

                response = (
                    self.transport.handle_request(
                        request
                    )
                )

            except BaseException as error:

                try:

                    self.engine.fail_exchange(
                        handle,
                        error,
                    )

                except Exception:

                    logger.error(
                        "Audit failure while recording "
                        "an HTTP transport exception"
                    )

                raise

            self.engine.mark_response_headers(
                handle
            )

            capture = BoundedResponseCapture(

                self.engine,

                handle,

                response,
            )

            if response.is_stream_consumed:

                capture.observe(response.content)

                capture.complete()

                return response

            response.stream = AuditedSyncStream(

                response.stream,

                capture,
            )

            return response

        def close(self) -> None:

            self.transport.close()

    # =====================================================
    # Asynchronous HTTP Transport
    # =====================================================

    class AuditedAsyncTransport(
        http_library.AsyncBaseTransport
    ):

        def __init__(
            self,
            engine: HttpAuditEngine,
            transport=None,
        ) -> None:

            self.engine = engine

            self.transport = (

                transport

                if transport is not None

                else http_library.AsyncHTTPTransport(
                    retries=0
                )
            )

        async def handle_async_request(
            self,
            request,
        ):

            if not self.engine.settings.http_audit_enabled:

                return await (
                    self.transport.handle_async_request(
                        request
                    )
                )

            handle = create_audit_handle(
                self.engine,
                request,
            )

            try:

                response = await (
                    self.transport.handle_async_request(
                        request
                    )
                )

            except BaseException as error:

                try:

                    self.engine.fail_exchange(
                        handle,
                        error,
                    )

                except Exception:

                    logger.error(
                        "Audit failure while recording "
                        "an asynchronous HTTP exception"
                    )

                raise

            self.engine.mark_response_headers(
                handle
            )

            capture = BoundedResponseCapture(

                self.engine,

                handle,

                response,
            )

            if response.is_stream_consumed:

                capture.observe(response.content)

                capture.complete()

                return response

            response.stream = AuditedAsyncStream(

                response.stream,

                capture,
            )

            return response

        async def aclose(self) -> None:

            await self.transport.aclose()

    return (
        AuditedSyncTransport,
        AuditedAsyncTransport,
    )


# =========================================================
# Generate HTTPX and HTTPX2 Implementations
# =========================================================

(
    AuditedHttpxTransport,
    AuditedAsyncHttpxTransport,
) = build_transport_classes(httpx)


(
    AuditedHttpx2Transport,
    AuditedAsyncHttpx2Transport,
) = build_transport_classes(httpx2)


# =========================================================
# Audited HTTP Client Factory
# =========================================================

class AuditedHttpClientFactory:
    """
    Centralized creation of audited HTTPX and HTTPX2 clients.

    Used by:

    - OAuth2 and OIDC clients
    - Keycloak token exchange
    - Spring Boot REST API clients
    - MCP SDK
    - Anthropic SDK
    """

    def __init__(
        self,
        engine: HttpAuditEngine,
    ) -> None:

        self.engine = engine

        self.settings = engine.settings

    # -----------------------------------------------------
    # HTTP Timeout Configuration
    # -----------------------------------------------------

    def _timeout(self, library):

        return library.Timeout(

            connect=self.settings.http_connect_timeout_seconds,

            read=self.settings.http_read_timeout_seconds,

            write=self.settings.http_write_timeout_seconds,

            pool=self.settings.http_pool_timeout_seconds,
        )

    # -----------------------------------------------------
    # HTTP Connection Pool Configuration
    # -----------------------------------------------------

    def _limits(self, library):

        return library.Limits(

            max_connections=(
                self.settings.http_max_connections
            ),

            max_keepalive_connections=(
                self.settings.http_max_keepalive_connections
            ),
        )

    # -----------------------------------------------------
    # HTTPX Synchronous Client
    # -----------------------------------------------------

    def create_httpx_client(
        self,
        **kwargs,
    ) -> httpx.Client:

        options = dict(kwargs)

        underlying = options.pop(
            "transport",
            None,
        )

        if underlying is None:

            underlying = httpx.HTTPTransport(

                verify=True,

                trust_env=False,

                limits=self._limits(httpx),

                retries=0,
            )

        transport = AuditedHttpxTransport(

            self.engine,

            underlying,
        )

        options.setdefault(
            "timeout",
            self._timeout(httpx),
        )

        options.setdefault(
            "follow_redirects",
            False,
        )

        options["trust_env"] = False

        return httpx.Client(

            transport=transport,

            **options,
        )

    # -----------------------------------------------------
    # HTTPX Asynchronous Client
    # -----------------------------------------------------

    def create_async_httpx_client(
        self,
        **kwargs,
    ) -> httpx.AsyncClient:

        options = dict(kwargs)

        underlying = options.pop(
            "transport",
            None,
        )

        if underlying is None:

            underlying = httpx.AsyncHTTPTransport(

                verify=True,

                trust_env=False,

                limits=self._limits(httpx),

                retries=0,
            )

        transport = AuditedAsyncHttpxTransport(

            self.engine,

            underlying,
        )

        options.setdefault(
            "timeout",
            self._timeout(httpx),
        )

        options.setdefault(
            "follow_redirects",
            False,
        )

        options["trust_env"] = False

        return httpx.AsyncClient(

            transport=transport,

            **options,
        )

    # -----------------------------------------------------
    # HTTPX2 Synchronous Client
    # -----------------------------------------------------

    def create_httpx2_client(
        self,
        **kwargs,
    ) -> httpx2.Client:

        options = dict(kwargs)

        underlying = options.pop(
            "transport",
            None,
        )

        if underlying is None:

            underlying = httpx2.HTTPTransport(

                verify=True,

                trust_env=False,

                limits=self._limits(httpx2),

                retries=0,
            )

        transport = AuditedHttpx2Transport(

            self.engine,

            underlying,
        )

        options.setdefault(
            "timeout",
            self._timeout(httpx2),
        )

        options.setdefault(
            "follow_redirects",
            False,
        )

        options["trust_env"] = False

        return httpx2.Client(

            transport=transport,

            **options,
        )

    # -----------------------------------------------------
    # HTTPX2 Asynchronous Client
    # -----------------------------------------------------

    def create_async_httpx2_client(
        self,
        **kwargs,
    ) -> httpx2.AsyncClient:

        options = dict(kwargs)

        underlying = options.pop(
            "transport",
            None,
        )

        if underlying is None:

            underlying = httpx2.AsyncHTTPTransport(

                verify=True,

                trust_env=False,

                limits=self._limits(httpx2),

                retries=0,
            )

        transport = AuditedAsyncHttpx2Transport(

            self.engine,

            underlying,
        )

        options.setdefault(
            "timeout",
            self._timeout(httpx2),
        )

        options.setdefault(
            "follow_redirects",
            False,
        )

        options["trust_env"] = False

        return httpx2.AsyncClient(

            transport=transport,

            **options,
        )

    # -----------------------------------------------------
    # MCP SDK HTTP Client Factory
    # -----------------------------------------------------

    def create_mcp_http_client(
        self,
        headers=None,
        timeout=None,
        auth=None,
    ) -> httpx.AsyncClient:

        options = {}

        if headers is not None:

            options["headers"] = headers

        if timeout is not None:

            options["timeout"] = timeout

        if auth is not None:

            options["auth"] = auth

        return self.create_async_httpx_client(
            **options
        )