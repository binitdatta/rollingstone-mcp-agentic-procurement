"""Read-only Procurement MCP server, using the shared RollingStone security foundation."""
import logging
import os
import re
from contextvars import ContextVar
from pathlib import Path
from typing import Any
from uuid import uuid4

import anyio
import uvicorn
from dotenv import load_dotenv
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

ROOT = Path(__file__).resolve().parents[1]
NAME = 'procurement-mcp'
AI_CLIENT = 'ai-procurement-employee'
ROLE = 'procurement.read'
SCOPE = 'access-procurement-mcp'
ISSUER = 'http://localhost:8080/realms/rollingstone-procurement'
API = 'http://localhost:8083/api/v1'
SUBJECT_TOKEN = ContextVar('procurement_subject_token', default=None)
LOG = logging.getLogger(NAME)

class SecurityMiddleware:
    def __init__(self, app, validator):
        self.app, self.validator = app, validator

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        correlation = headers.get('x-correlation-id', '')
        if not re.fullmatch(r'[A-Za-z0-9._-]{1,80}', correlation):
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
                    values[0], required_roles=[ROLE], required_scopes=[SCOPE]))
        except JwksRetrievalError:
            await deny(503, 'temporarily_unavailable')
            return
        except JwtAuthorizationError:
            await deny(403, 'insufficient_scope')
            return
        except JwtValidationError:
            await deny(401, 'invalid_token')
            return
        context = self.validator.create_authenticated_context(principal,
            application_name=NAME, correlation_id=correlation)
        marker = SUBJECT_TOKEN.set(token)
        try:
            with execution_scope(context):
                await self.app(scope, receive, correlated_send)
        finally:
            SUBJECT_TOKEN.reset(marker)


def create_app(factory, exchanger, validator, client):
    mcp = FastMCP(name='RollingStone Procurement MCP Server',
        instructions='Read-only procurement analytics. Results are paginated. Outstanding quantities include issued and partially received orders only; do not double count inbound shipments.',
        host='127.0.0.1', port=9003, streamable_http_path='/mcp',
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
            response = client.get(API + path, params=params, headers={**get_context_headers(),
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

    return SecurityMiddleware(mcp.streamable_http_app(), validator)


def main():
    load_dotenv(ROOT / '.env')
    secret = os.environ.get('ROLLINGSTONE_PROCUREMENT_MCP_CLIENT_SECRET','').strip()
    if not secret:
        raise SystemExit('Missing ROLLINGSTONE_PROCUREMENT_MCP_CLIENT_SECRET in .env')
    publisher = create_default_audit_publisher(audit_directory=str(ROOT / 'audit'), application_name=NAME,
        durable_write=True, fail_on_error=True)
    factory = AuditedHttpClientFactory(HttpAuditEngine(publisher))
    try:
        with OAuth2TokenClient(factory, client_id=NAME, client_secret=secret, issuer_uri=ISSUER) as exchanger:
            with KeycloakJwtValidator(factory, expected_audience=NAME, issuer_uri=ISSUER,
                allowed_authorized_parties=[AI_CLIENT], ai_employee_clients=[AI_CLIENT]) as validator:
                with factory.create_httpx_client(headers={'Accept-Encoding':'identity'}) as client:
                    app = create_app(factory, exchanger, validator, client)
                    uvicorn.run(app, host='127.0.0.1', port=9003, lifespan='on')
    finally:
        publisher.close()

if __name__ == '__main__':
    main()
