"""Opt-in transactional Procurement MCP server, preserving the original 13 read tools."""
import logging
import os
import re
from contextvars import ContextVar
from typing import Any
from pydantic import StrictInt
from uuid import uuid4

import anyio
from contextlib import ExitStack
from urllib.parse import urlsplit
import uvicorn
from mcp.server.fastmcp import FastMCP
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

from rollingstone_common.execution_context import (
    ActorType, create_execution_context, execution_scope, get_context_headers,
)
from rollingstone_http.audit_engine import HttpAuditEngine
from rollingstone_http.audited_transport import AuditedHttpClientFactory
from rollingstone_governance.event_publisher import create_default_audit_publisher
from rollingstone_security.oauth2_token_client import OAuth2TokenClient
from rollingstone_security.jwt_validator import (
    KeycloakJwtValidator, JwtValidationError, JwtAuthorizationError, JwksRetrievalError,
)

NAME = 'procurement-transaction-mcp'
ROLE = 'procurement.read'
PRINCIPAL = ContextVar('procurement_principal', default=None)
SUBJECT_TOKEN = ContextVar('procurement_subject_token', default=None)
LOG = logging.getLogger(NAME)

class SecurityMiddleware:
    def __init__(self, app, validator, required_scope):
        self.app, self.validator = app, validator
        self.required_scope = required_scope

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        correlation = headers.get('x-correlation-id', '')
        if not re.fullmatch(r'[A-Za-z0-9._-]{1,64}', correlation):
            correlation = str(uuid4())

        async def correlated_send(message):
            if message['type'] == 'http.response.start':
                MutableHeaders(scope=message)['X-Correlation-ID'] = correlation
            await send(message)

        async def deny(status, error):
            response_headers = {'Cache-Control': 'no-store'}
            if status in (401, 403):
                response_headers['WWW-Authenticate'] = f'Bearer error="{error}"'
            await JSONResponse({'error': error, 'correlationId': correlation},
                               status_code=status, headers=response_headers)(scope, receive, correlated_send)

        values = headers.getlist('authorization')
        if len(values) != 1:
            await deny(401, 'invalid_token')
            return
        try:
            token = self.validator.extract_bearer_token(values[0])
            pre = create_execution_context(actor_name='procurement-mcp-authentication',
                actor_type=ActorType.SYSTEM, application_name=NAME, correlation_id=correlation)
            with execution_scope(pre):
                principal = await anyio.to_thread.run_sync(lambda: self.validator.authenticate(
                    values[0], required_roles=[ROLE], required_scopes=[self.required_scope]))
        except JwksRetrievalError:
            await deny(503, 'temporarily_unavailable')
            return
        except JwtAuthorizationError:
            await deny(403, 'insufficient_scope')
            return
        except JwtValidationError:
            await deny(401, 'invalid_token')
            return
        if set(principal.audiences) != {self.validator.expected_audience}:
            await deny(401, 'invalid_token')
            return
        context = self.validator.create_authenticated_context(principal,
            application_name=NAME, correlation_id=correlation)
        marker = SUBJECT_TOKEN.set(token)
        identity_marker = PRINCIPAL.set(principal)
        try:
            with execution_scope(context):
                await self.app(scope, receive, correlated_send)
        finally:
            PRINCIPAL.reset(identity_marker)
            SUBJECT_TOKEN.reset(marker)


def create_app(factory, exchanger, validator, client, *, api, port, required_scope, downstream_validator, transactions_enabled=False, issuance_enabled=False):
    if transactions_enabled and downstream_validator is None:
        raise ValueError("Transactional tools require downstream JWT validation")
    mcp = FastMCP(name='RollingStone Procurement MCP Server',
        instructions=('Transactional tools create drafts or pending approvals only; no issuance. ' if transactions_enabled else 'Read-only procurement analytics. ')+ '  Results are paginated. Outstanding quantities include issued and partially received orders only; do not double count inbound shipments.',
        host='127.0.0.1', port=port, streamable_http_path='/mcp',
        stateless_http=True, json_response=True)

    def query(path, page=0, size=20, **filters):
        token = SUBJECT_TOKEN.get()
        if not token:
            raise RuntimeError('Authenticated MCP execution required')
        if not 0 <= page <= 10000 or not 1 <= size <= 100:
            raise ValueError('Invalid page or size')
        params = {'page': page, 'size': size}
        for key, value in filters.items():
            if value is not None:
                params[key] = value
        try:
            delegated = exchanger.exchange_token(subject_token=token, audience='procurement-api')
            response = client.get(api + path, params=params, headers={**get_context_headers(),
                'Authorization':delegated.get_authorization_header(), 'Accept-Encoding':'identity'})
            response.raise_for_status()
            result = response.json()
            if result.get('success') is not True or not isinstance(result.get('data',{}).get('items'),list):
                raise ValueError('Invalid Procurement API result')
            return result
        except Exception as exc:
            LOG.warning('Procurement query failed: %s (path=%s)', type(exc).__name__, path)
            if isinstance(exc, TypeError):
                LOG.exception('Procurement implementation error')
            raise RuntimeError('Procurement query failed; consult correlated audit journal') from None

    async def run(path, **kwargs):
        return await anyio.to_thread.run_sync(lambda: query(path, **kwargs))

    @mcp.tool()
    async def list_purchase_orders(warehouse_code: str | None = None, supplier_code: str | None = None, status: str | None = None, po_number: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Purchase order headers, status, amounts and delivery dates. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/purchase-orders', warehouseCode=warehouse_code, supplierCode=supplier_code, status=status, poNumber=po_number, page=page, size=size)

    @mcp.tool()
    async def list_purchase_order_lines(warehouse_code: str | None = None, supplier_code: str | None = None, status: str | None = None, po_number: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Purchase order lines, unit prices, ordered and received quantities. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/purchase-order-lines', warehouseCode=warehouse_code, supplierCode=supplier_code, status=status, poNumber=po_number, productSku=product_sku, page=page, size=size)

    @mcp.tool()
    async def get_purchase_order_history(warehouse_code: str | None = None, supplier_code: str | None = None, po_number: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Purchase order status history and actor attribution. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/procurement/order-history', warehouseCode=warehouse_code, supplierCode=supplier_code, poNumber=po_number, page=page, size=size)

    @mcp.tool()
    async def list_open_purchase_order_lines(warehouse_code: str | None = None, supplier_code: str | None = None, status: str | None = None, po_number: str | None = None, product_sku: str | None = None, delivery_status: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Outstanding lines on issued or partially received purchase orders. Delivery status OVERDUE or EXPECTED. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/procurement/open-order-lines', warehouseCode=warehouse_code, supplierCode=supplier_code, status=status, poNumber=po_number, productSku=product_sku, deliveryStatus=delivery_status, page=page, size=size)

    @mcp.tool()
    async def get_procurement_budgets(warehouse_code: str | None = None, status: str | None = None, currency: str | None = None, budget_code: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Allocated, reserved, committed and available budget amounts. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/procurement/budgets', warehouseCode=warehouse_code, status=status, currency=currency, budgetCode=budget_code, page=page, size=size)

    @mcp.tool()
    async def list_pending_approvals(warehouse_code: str | None = None, supplier_code: str | None = None, po_number: str | None = None, currency: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Pending approval requests and their policy snapshots. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/procurement/pending-approvals', warehouseCode=warehouse_code, supplierCode=supplier_code, poNumber=po_number, currency=currency, page=page, size=size)

    @mcp.tool()
    async def list_approval_policies(currency: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Approval thresholds, roles, effective dates and approval counts. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/procurement/approval-policies', currency=currency, page=page, size=size)

    @mcp.tool()
    async def list_purchase_requisitions(warehouse_code: str | None = None, status: str | None = None, requisition_number: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Purchase requisitions and status. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/requisitions', warehouseCode=warehouse_code, status=status, requisitionNumber=requisition_number, page=page, size=size)

    @mcp.tool()
    async def list_requisition_lines(warehouse_code: str | None = None, status: str | None = None, requisition_number: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Requisition lines, requested quantities and estimated prices. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/requisition-lines', warehouseCode=warehouse_code, status=status, requisitionNumber=requisition_number, productSku=product_sku, page=page, size=size)

    @mcp.tool()
    async def list_approval_requests(po_number: str | None = None, warehouse_code: str | None = None, supplier_code: str | None = None, currency: str | None = None, status: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Approval requests and immutable approval policy snapshots. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/procurement/approval-requests', poNumber=po_number, warehouseCode=warehouse_code, supplierCode=supplier_code, currency=currency, status=status, page=page, size=size)

    @mcp.tool()
    async def list_approval_history(po_number: str | None = None, warehouse_code: str | None = None, supplier_code: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Human approval decisions and history. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/procurement/approval-history', poNumber=po_number, warehouseCode=warehouse_code, supplierCode=supplier_code, page=page, size=size)

    @mcp.tool()
    async def get_outstanding_quantities(warehouse_code: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Outstanding and overdue quantities grouped by warehouse and SKU. Includes issued and partially received orders only; do not add inbound shipment quantities for the same orders. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/procurement/outstanding-quantities', warehouseCode=warehouse_code, productSku=product_sku, page=page, size=size)

    @mcp.tool()
    async def get_supplier_purchasing_history(supplier_code: str | None = None, currency: str | None = None, status: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Purchase order amounts and counts grouped by supplier, currency and status. Not actual paid spend; do not sum across currencies. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/procurement/supplier-history', supplierCode=supplier_code, currency=currency, status=status, page=page, size=size)

    if transactions_enabled:
        from rollingstone_mcp.procurement_write_tools import execute
        async def write(operation, **arguments):
            return await anyio.to_thread.run_sync(lambda: execute(operation, arguments,
                principal=PRINCIPAL.get(), token=SUBJECT_TOKEN.get(), exchanger=exchanger,
                client=client, api=api, headers=get_context_headers(), downstream_validator=downstream_validator, issuance_enabled=issuance_enabled))

        @mcp.tool()
        async def create_purchase_requisition(offer_code: str, quantity: StrictInt, required_by: str, justification: str, decision_reference: str, idempotency_key: str) -> dict[str, Any]:
            """Create a DRAFT from an approved sourcing offer. No budget reservation. Supply a stable unique idempotency key per intended command; never invent price or identity. Inspect success and httpStatus."""
            return await write('create',offer_code=offer_code,quantity=quantity,required_by=required_by,justification=justification,decision_reference=decision_reference,idempotency_key=idempotency_key)

        @mcp.tool()
        async def submit_purchase_requisition(requisition_number: str, idempotency_key: str) -> dict[str, Any]:
            """Submit an owned requisition. Normally pending human approval; explicitly enabled Step 113 isolated backends can return AUTONOMOUS_ISSUED. Inspect authorization and status. Retry uncertain outcomes only with the original key and payload."""
            return await write('submit',requisition_number=requisition_number,idempotency_key=idempotency_key)

        @mcp.tool()
        async def cancel_purchase_requisition(requisition_number: str, idempotency_key: str) -> dict[str, Any]:
            """Cancel an owned draft or pending-approval requisition and release its reservation. Requires procurement.submit. Retry uncertain outcomes only with the original key."""
            return await write('cancel',requisition_number=requisition_number,idempotency_key=idempotency_key)

    return SecurityMiddleware(mcp.streamable_http_app(), validator, required_scope)


def main():
    # No defaults for deployment-sensitive settings or credentials. Never use the existing read-only secret.
    def required(name):
        value=os.environ.get(name,'').strip()
        if not value: raise SystemExit('Missing '+name)
        return value
    name=required('STEP110_MCP_CLIENT_ID')
    secret=required('STEP110_MCP_CLIENT_SECRET')
    scope=required('STEP110_MCP_SCOPE')
    allowed=required('STEP110_ALLOWED_CLIENTS').split(',')
    issuer=required('STEP110_ISSUER')
    api=required('STEP110_API_URL')
    port=int(required('STEP110_MCP_PORT'))
    parsed=urlsplit(api)
    if parsed.scheme!='http' or parsed.hostname!='127.0.0.1' or not parsed.port or parsed.path!='/api/v1' or parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise SystemExit('Step 110 isolated runner requires a loopback API URL ending /api/v1')
    if parsed.port in (8080,8081,8082,8083,8084,8085) or port in (8080,8081,8082,8083,8084,8085,9001,9002,9003,9004) or port==parsed.port:
        raise SystemExit('Refusing existing POC service ports')
    publisher=create_default_audit_publisher(audit_directory=required('STEP110_AUDIT_DIR'),application_name=NAME,durable_write=True,fail_on_error=True)
    factory=AuditedHttpClientFactory(HttpAuditEngine(publisher))
    try:
        with ExitStack() as stack:
            exchanger=stack.enter_context(OAuth2TokenClient(factory,client_id=name,client_secret=secret,issuer_uri=issuer))
            validator=stack.enter_context(KeycloakJwtValidator(factory,expected_audience=name,issuer_uri=issuer,allowed_authorized_parties=allowed,ai_employee_clients=allowed))
            downstream=stack.enter_context(KeycloakJwtValidator(factory,expected_audience='procurement-api',issuer_uri=issuer,allowed_authorized_parties=[name]))
            client=stack.enter_context(factory.create_httpx_client(headers={'Accept-Encoding':'identity'}))
            app=create_app(factory,exchanger,validator,client,api=api,port=port,required_scope=scope,transactions_enabled=True,downstream_validator=downstream,issuance_enabled=os.environ.get("STEP113_ISSUANCE_ENABLED")=="true")
            uvicorn.run(app,host='127.0.0.1',port=port,lifespan='on')
    finally:
        publisher.close()

if __name__=='__main__': main()
