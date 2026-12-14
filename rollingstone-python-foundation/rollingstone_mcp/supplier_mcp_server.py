import logging
import getpass
import os
import re

from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import anyio
import uvicorn

from mcp.server.fastmcp import FastMCP

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from rollingstone_common.execution_context import (
    ActorType,
    create_execution_context,
    execution_scope,
    get_context_headers,
)

from rollingstone_http.audit_engine import (
    HttpAuditEngine,
)

from rollingstone_http.audited_transport import (
    AuditedHttpClientFactory,
)

from rollingstone_governance.event_publisher import (
    create_default_audit_publisher,
)

from rollingstone_security.oauth2_token_client import (
    OAuth2TokenClient,
)

from rollingstone_security.jwt_validator import (
    AuthenticatedPrincipal,
    KeycloakJwtValidator,
    JwtValidationError,
    JwtAuthorizationError,
    JwksRetrievalError,
)


# =========================================================
# Server Configuration
# =========================================================

APPLICATION_NAME = "supplier-mcp"

SERVER_HOST = "127.0.0.1"

SERVER_PORT = 9001

MCP_PATH = "/mcp"

MCP_AUDIENCE = "supplier-mcp"

API_AUDIENCE = "supplier-api"

REQUIRED_ROLE = "supplier.read"

REQUIRED_SCOPE = "access-supplier-mcp"

AI_CLIENT_ID = "ai-procurement-employee"

KEYCLOAK_ISSUER = (
    "http://localhost:8080"
    "/realms/rollingstone-procurement"
)

SUPPLIER_API_URL = (
    "http://localhost:8081"
    "/api/v1/suppliers"
)

logger = logging.getLogger(
    APPLICATION_NAME
)


# =========================================================
# MCP Authenticated Security Context
# =========================================================

@dataclass(frozen=True, repr=False)
class McpSecurityContext:

    principal: AuthenticatedPrincipal

    subject_token: str


_current_security_context: ContextVar[
    McpSecurityContext | None
] = ContextVar(
    "supplier_mcp_security_context",
    default=None,
)


def get_security_context() -> McpSecurityContext:

    context = _current_security_context.get()

    if context is None:

        raise JwtValidationError(
            "Authenticated MCP security context required"
        )

    return context


# =========================================================
# Correlation ID Handling
# =========================================================

def resolve_correlation_id(
    headers: Headers,
) -> str:

    incoming = headers.get(
        "x-correlation-id"
    )

    if incoming and re.fullmatch(
        r"[A-Za-z0-9._-]{1,128}",
        incoming,
    ):

        return incoming

    return str(uuid4())


# =========================================================
# OAuth2 Resource Server ASGI Middleware
# =========================================================

class McpSecurityMiddleware:

    def __init__(
        self,
        app,
        validator: KeycloakJwtValidator,
    ):

        self.app = app

        self.validator = validator

    async def __call__(
        self,
        scope,
        receive,
        send,
    ):

        # Preserve the MCP SDK's ASGI lifecycle.

        if scope["type"] != "http":

            await self.app(
                scope,
                receive,
                send,
            )

            return

        headers = Headers(
            scope=scope
        )

        correlation_id = resolve_correlation_id(
            headers
        )

        async def correlated_send(message):

            if message["type"] == "http.response.start":

                response_headers = [
                    (key, value)
                    for key, value
                    in message.get("headers", [])
                    if key.lower() != b"x-correlation-id"
                ]

                response_headers.append(
                    (
                        b"x-correlation-id",
                        correlation_id.encode("ascii"),
                    )
                )

                message = {
                    **message,
                    "headers": response_headers,
                }

            await send(message)

        authorization = headers.get(
            "authorization"
        )

        try:

            if len(
                headers.getlist("authorization")
            ) != 1:

                raise JwtValidationError(
                    "Exactly one Authorization header required"
                )

            subject_token = (
                self.validator.extract_bearer_token(
                    authorization
                )
            )

            # Run synchronous JWT verification and possible
            # JWKS network retrieval outside the event loop.

            pre_authentication_context = (
                create_execution_context(

                    actor_name="supplier-mcp-authentication",

                    actor_type=ActorType.SYSTEM,

                    application_name=APPLICATION_NAME,

                    correlation_id=correlation_id,
                )
            )

            with execution_scope(
                pre_authentication_context
            ):

                principal = await anyio.to_thread.run_sync(

                    lambda: self.validator.authenticate(

                        authorization,

                        required_roles=[
                            REQUIRED_ROLE
                        ],

                        required_scopes=[
                            REQUIRED_SCOPE
                        ],
                    )
                )

        except JwtValidationError:

            logger.warning(

                "Authentication rejected "
                "correlation_id=%s",

                correlation_id,
            )

            response = JSONResponse(

                status_code=401,

                content={
                    "error": "invalid_token"
                },

                headers={

                    "WWW-Authenticate":
                        'Bearer realm="supplier-mcp", '
                        'error="invalid_token"',

                    "Cache-Control":
                        "no-store",
                },
            )

            await response(
                scope,
                receive,
                correlated_send,
            )

            return

        except JwtAuthorizationError:

            logger.warning(

                "Authorization rejected "
                "correlation_id=%s",

                correlation_id,
            )

            response = JSONResponse(

                status_code=403,

                content={
                    "error": "insufficient_scope"
                },

                headers={

                    "WWW-Authenticate":
                        'Bearer error="insufficient_scope", '
                        'scope="access-supplier-mcp"',

                    "Cache-Control":
                        "no-store",
                },
            )

            await response(
                scope,
                receive,
                correlated_send,
            )

            return

        except JwksRetrievalError as error:

            logger.error(

                "Trusted signing keys unavailable "
                "correlation_id=%s "
                "error_type=%s "
                "reason=%s",

                correlation_id,

                type(error).__name__,

                str(error),
            )

            response = JSONResponse(

                status_code=503,

                content={
                    "error": "temporarily_unavailable"
                },

                headers={
                    "Retry-After": "10",
                    "Cache-Control": "no-store",
                },
            )

            await response(
                scope,
                receive,
                correlated_send,
            )

            return

        # The authenticated identity originates from the
        # cryptographically verified JWT, not HTTP headers.

        execution_context = (
            self.validator.create_authenticated_context(

                principal,

                application_name=APPLICATION_NAME,

                correlation_id=correlation_id,
            )
        )

        security_context = McpSecurityContext(

            principal=principal,

            subject_token=subject_token,
        )

        context_token = (
            _current_security_context.set(
                security_context
            )
        )

        try:

            with execution_scope(execution_context):

                logger.info(

                    "MCP request authenticated "
                    "subject=%s "
                    "client=%s "
                    "method=%s "
                    "correlation_id=%s",

                    principal.subject,

                    principal.authorized_party,

                    scope.get("method"),

                    correlation_id,
                )

                await self.app(

                    scope,

                    receive,

                    correlated_send,
                )

        finally:

            _current_security_context.reset(
                context_token
            )


# =========================================================
# Supplier REST API Integration
# =========================================================

class SupplierApiClient:

    def __init__(
        self,
        http_client_factory: AuditedHttpClientFactory,
        token_client: OAuth2TokenClient,
    ):

        self.token_client = token_client

        self.http_client = (
            http_client_factory.create_httpx_client(

                headers={

                    "Accept":
                        "application/json",

                    "Accept-Encoding":
                        "identity",
                },

                follow_redirects=False,
            )
        )

    def list_suppliers(
        self,
        security_context: McpSecurityContext,
    ) -> dict[str, Any]:

        principal = security_context.principal

        # Defense-in-depth authorization at the
        # business operation boundary.

        principal.require_role(
            REQUIRED_ROLE
        )

        principal.require_scope(
            REQUIRED_SCOPE
        )

        logger.info(

            "Supplier list operation started "
            "subject=%s",

            principal.subject,
        )

        # -------------------------------------------------
        # OAuth2 Standard Token Exchange
        # -------------------------------------------------

        exchanged_token = (
            self.token_client.exchange_token(

                subject_token=(
                    security_context.subject_token
                ),

                audience=API_AUDIENCE,
            )
        )

        # -------------------------------------------------
        # Invoke the protected Spring Boot Resource Server
        # -------------------------------------------------

        response = self.http_client.get(

            SUPPLIER_API_URL,

            headers={

                **get_context_headers(),

                "Authorization": (
                    exchanged_token
                    .get_authorization_header()
                ),
            },
        )

        if response.status_code != 200:

            logger.warning(

                "Supplier API invocation rejected "
                "http_status=%s",

                response.status_code,
            )

            raise RuntimeError(

                "Supplier API invocation failed "
                f"with HTTP {response.status_code}"
            )

        result = response.json()

        if not isinstance(result, dict):

            raise RuntimeError(
                "Invalid Supplier API response"
            )

        if result.get("success") is not True:

            raise RuntimeError(
                "Supplier API returned an unsuccessful result"
            )

        data = result.get("data")

        if not isinstance(data, dict):

            raise RuntimeError(
                "Supplier API response data is invalid"
            )

        suppliers = data.get("items")

        if not isinstance(suppliers, list):

            raise RuntimeError(
                "Supplier API response items are invalid"
            )

        logger.info(

            "Supplier list operation completed "
            "subject=%s returned=%s total=%s",

            principal.subject,

            len(suppliers),

            data.get("totalElements"),
        )

        return result

    def close(self):

        self.http_client.close()


# =========================================================
# MCP Server Application Factory
# =========================================================

def create_mcp_application(
    validator: KeycloakJwtValidator,
    supplier_api_client: SupplierApiClient,
):

    mcp = FastMCP(

        name="RollingStone Supplier MCP Server",

        instructions=(
            "Provides authorized read-only access to "
            "the RollingStone supplier reference service. "
            "All operations require authenticated OAuth2 "
            "access tokens. Supplier data is retrieved "
            "from the enterprise Supplier REST API."
        ),

        host=SERVER_HOST,

        port=SERVER_PORT,

        streamable_http_path=MCP_PATH,

        stateless_http=True,

        json_response=True,
    )

    # =====================================================
    # MCP Tool: list_suppliers
    # =====================================================

    @mcp.tool()
    async def list_suppliers() -> dict[str, Any]:
        """
        Retrieve supplier reference data from the
        RollingStone Supplier Management System.

        Returns the current page of suppliers including:

        - Supplier code
        - Supplier legal name
        - Operational status
        - Qualification status
        - Risk classification
        - Pagination metadata

        This is a read-only operation.

        Required permission: supplier.read.
        """

        security_context = get_security_context()

        try:

            # The shared OAuth2 client and Supplier API
            # client are synchronous. Execute them in an
            # AnyIO worker thread instead of blocking
            # the asynchronous MCP server.

            result = await anyio.to_thread.run_sync(

                supplier_api_client.list_suppliers,

                security_context,
            )

            return result

        except JwtAuthorizationError:

            logger.warning(
                "MCP supplier tool authorization rejected"
            )

            raise RuntimeError(

                "Supplier operation is not authorized"

            ) from None

        except Exception as error:

            # Do not expose internal URLs, OAuth2 tokens,
            # client credentials or backend response bodies.

            logger.error(

                "MCP supplier tool failed "
                "error_type=%s",

                type(error).__name__,
            )

            raise RuntimeError(

                "Supplier data retrieval failed"

            ) from None

    # =====================================================
    # Official MCP Streamable HTTP ASGI Application
    # =====================================================

    mcp_app = mcp.streamable_http_app()

    # Wrap the actual MCP SDK application without replacing
    # or manually implementing its JSON-RPC protocol.

    secured_app = McpSecurityMiddleware(

        app=mcp_app,

        validator=validator,
    )

    return secured_app


# =========================================================
# Server Startup
# =========================================================

def main():

    logging.basicConfig(

        level=logging.INFO,

        format=(
            "%(asctime)s "
            "%(levelname)s "
            "%(name)s: "
            "%(message)s"
        ),
    )

    print(
        "\n=============================================="
    )

    print(
        " ROLLINGSTONE SUPPLIER MCP SERVER"
    )

    print(
        "=============================================="
    )

    mcp_client_secret = os.environ.get(
        "ROLLINGSTONE_SUPPLIER_MCP_CLIENT_SECRET"
    )

    if not mcp_client_secret:

        mcp_client_secret = getpass.getpass(

            "Enter supplier-mcp client secret: "
        )

    if not mcp_client_secret.strip():

        raise RuntimeError(

            "Supplier MCP client secret is required"
        )

    publisher = create_default_audit_publisher(

        audit_directory="audit",

        application_name=APPLICATION_NAME,

        console_enabled=True,

        file_enabled=True,

        memory_enabled=False,

        durable_write=True,

        fail_on_error=True,
    )

    engine = HttpAuditEngine(
        publisher
    )

    factory = AuditedHttpClientFactory(
        engine
    )

    try:

        with OAuth2TokenClient(

            factory,

            client_id=APPLICATION_NAME,

            client_secret=mcp_client_secret,

            issuer_uri=KEYCLOAK_ISSUER,

        ) as token_client:

            with KeycloakJwtValidator(

                factory,

                issuer_uri=KEYCLOAK_ISSUER,

                expected_audience=MCP_AUDIENCE,

                allowed_authorized_parties={
                    AI_CLIENT_ID
                },

                ai_employee_clients={
                    AI_CLIENT_ID
                },

            ) as validator:

                supplier_api_client = SupplierApiClient(

                    http_client_factory=factory,

                    token_client=token_client,
                )

                try:

                    app = create_mcp_application(

                        validator=validator,

                        supplier_api_client=(
                            supplier_api_client
                        ),
                    )

                    print(
                        "\nApplication       :",
                        APPLICATION_NAME,
                    )

                    print(
                        "MCP Endpoint      :",
                        f"http://{SERVER_HOST}:"
                        f"{SERVER_PORT}{MCP_PATH}",
                    )

                    print(
                        "Transport         :",
                        "Streamable HTTP",
                    )

                    print(
                        "Response Mode     :",
                        "JSON",
                    )

                    print(
                        "Session Mode      :",
                        "Stateless",
                    )

                    print(
                        "Authentication    :",
                        "OAuth2 Bearer JWT",
                    )

                    print(
                        "Expected Audience :",
                        MCP_AUDIENCE,
                    )

                    print(
                        "Backend Audience  :",
                        API_AUDIENCE,
                    )

                    print(
                        "Required Role     :",
                        REQUIRED_ROLE,
                    )

                    print(
                        "Registered Tool   :",
                        "list_suppliers",
                    )

                    print(
                        "HTTP Auditing     :",
                        "Enabled",
                    )

                    print(
                        "Audit File        :",
                        "audit/supplier-mcp-http-audit.jsonl",
                    )

                    print(
                        "\n==============================================\n"
                    )

                    uvicorn.run(

                        app,

                        host=SERVER_HOST,

                        port=SERVER_PORT,

                        log_level="info",

                        access_log=True,

                        lifespan="on",
                    )

                finally:

                    supplier_api_client.close()

    finally:

        publisher.close()


if __name__ == "__main__":

    main()