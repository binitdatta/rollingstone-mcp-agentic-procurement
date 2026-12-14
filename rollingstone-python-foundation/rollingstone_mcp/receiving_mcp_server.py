"""Read-only Receiving MCP server, using the shared RollingStone security foundation."""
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
NAME = 'receiving-mcp'
AI_CLIENT = 'ai-procurement-employee'
ROLE = 'receiving.read'
SCOPE = 'access-receiving-mcp'
ISSUER = 'http://localhost:8080/realms/rollingstone-procurement'
API = 'http://localhost:8084/api/v1'
SUBJECT_TOKEN = ContextVar('receiving_subject_token', default=None)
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
            pre = create_execution_context(actor_name='receiving-mcp-authentication',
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
    mcp = FastMCP(name='RollingStone Receiving MCP Server',
        instructions='Read-only receiving analytics. Results are paginated. Outstanding inbound quantities overlap open purchase orders; reconcile by PO and line, never add both totals.',
        host='127.0.0.1', port=9004, streamable_http_path='/mcp',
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
            delegated = exchanger.exchange_token(subject_token=token, audience='receiving-api')
            response = client.get(API + path, params=params, headers={**get_context_headers(),
                'Authorization':delegated.get_authorization_header(), 'Accept-Encoding':'identity'})
            response.raise_for_status()
            result = response.json()
            if result.get('success') is not True or not isinstance(result.get('data',{}).get('items'),list):
                raise ValueError('Invalid Receiving API result')
            return result
        except Exception as exc:
            LOG.warning('Receiving query failed: %s (path=%s)', type(exc).__name__, path)
            if isinstance(exc, TypeError):
                LOG.exception('Receiving implementation error')
            raise RuntimeError('Receiving query failed; consult correlated audit journal') from None

    async def run(path, **kwargs):
        return await anyio.to_thread.run_sync(lambda: query(path, **kwargs))

    @mcp.tool()
    async def list_inbound_shipments(shipment_number: str | None = None, po_number: str | None = None, supplier_code: str | None = None, warehouse_code: str | None = None, status: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Shipment headers and expected arrivals. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/inbound-shipments', shipmentNumber=shipment_number, poNumber=po_number, supplierCode=supplier_code, warehouseCode=warehouse_code, status=status, page=page, size=size)

    @mcp.tool()
    async def list_inbound_shipment_lines(shipment_number: str | None = None, po_number: str | None = None, supplier_code: str | None = None, warehouse_code: str | None = None, status: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Expected, accepted, received and outstanding quantities by shipment line. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/inbound-shipment-lines', shipmentNumber=shipment_number, poNumber=po_number, supplierCode=supplier_code, warehouseCode=warehouse_code, status=status, productSku=product_sku, page=page, size=size)

    @mcp.tool()
    async def list_open_inbound_lines(shipment_number: str | None = None, po_number: str | None = None, supplier_code: str | None = None, warehouse_code: str | None = None, status: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Outstanding active inbound shipment lines; reconcile with open purchase orders. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/receiving/open-inbound-lines', shipmentNumber=shipment_number, poNumber=po_number, supplierCode=supplier_code, warehouseCode=warehouse_code, status=status, productSku=product_sku, page=page, size=size)

    @mcp.tool()
    async def list_overdue_shipments(shipment_number: str | None = None, po_number: str | None = None, supplier_code: str | None = None, warehouse_code: str | None = None, status: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Overdue active shipment lines with outstanding quantity. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/receiving/overdue-shipments', shipmentNumber=shipment_number, poNumber=po_number, supplierCode=supplier_code, warehouseCode=warehouse_code, status=status, productSku=product_sku, page=page, size=size)

    @mcp.tool()
    async def list_advance_shipment_notices(asn_number: str | None = None, shipment_number: str | None = None, po_number: str | None = None, supplier_code: str | None = None, warehouse_code: str | None = None, source_system: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Advance shipment notice metadata; raw payload excluded. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/receiving/asns', asnNumber=asn_number, shipmentNumber=shipment_number, poNumber=po_number, supplierCode=supplier_code, warehouseCode=warehouse_code, sourceSystem=source_system, page=page, size=size)

    @mcp.tool()
    async def list_goods_receipts(receipt_number: str | None = None, shipment_number: str | None = None, po_number: str | None = None, supplier_code: str | None = None, warehouse_code: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Goods receipt headers. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/goods-receipts', receiptNumber=receipt_number, shipmentNumber=shipment_number, poNumber=po_number, supplierCode=supplier_code, warehouseCode=warehouse_code, page=page, size=size)

    @mcp.tool()
    async def list_goods_receipt_lines(receipt_number: str | None = None, shipment_number: str | None = None, po_number: str | None = None, supplier_code: str | None = None, warehouse_code: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Received, accepted, rejected and quarantined quantities. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/goods-receipt-lines', receiptNumber=receipt_number, shipmentNumber=shipment_number, poNumber=po_number, supplierCode=supplier_code, warehouseCode=warehouse_code, productSku=product_sku, page=page, size=size)

    @mcp.tool()
    async def list_quality_inspections(inspection_number: str | None = None, receipt_number: str | None = None, shipment_number: str | None = None, po_number: str | None = None, supplier_code: str | None = None, warehouse_code: str | None = None, status: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Inspection headers and status. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/receiving/quality-inspections', inspectionNumber=inspection_number, receiptNumber=receipt_number, shipmentNumber=shipment_number, poNumber=po_number, supplierCode=supplier_code, warehouseCode=warehouse_code, status=status, page=page, size=size)

    @mcp.tool()
    async def list_quality_inspection_lines(inspection_number: str | None = None, receipt_number: str | None = None, shipment_number: str | None = None, po_number: str | None = None, supplier_code: str | None = None, warehouse_code: str | None = None, status: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Inspected and defective quantities by product. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/receiving/quality-inspection-lines', inspectionNumber=inspection_number, receiptNumber=receipt_number, shipmentNumber=shipment_number, poNumber=po_number, supplierCode=supplier_code, warehouseCode=warehouse_code, status=status, productSku=product_sku, page=page, size=size)

    @mcp.tool()
    async def list_receiving_discrepancies(discrepancy_number: str | None = None, discrepancy_type: str | None = None, status: str | None = None, shipment_number: str | None = None, po_number: str | None = None, supplier_code: str | None = None, warehouse_code: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Receiving discrepancies including resolved cases. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/receiving/discrepancies', discrepancyNumber=discrepancy_number, discrepancyType=discrepancy_type, status=status, shipmentNumber=shipment_number, poNumber=po_number, supplierCode=supplier_code, warehouseCode=warehouse_code, productSku=product_sku, page=page, size=size)

    @mcp.tool()
    async def list_open_receiving_discrepancies(discrepancy_number: str | None = None, discrepancy_type: str | None = None, status: str | None = None, po_number: str | None = None, supplier_code: str | None = None, warehouse_code: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Unresolved receiving discrepancies. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/receiving/open-discrepancies', discrepancyNumber=discrepancy_number, discrepancyType=discrepancy_type, status=status, poNumber=po_number, supplierCode=supplier_code, warehouseCode=warehouse_code, productSku=product_sku, page=page, size=size)

    @mcp.tool()
    async def get_supplier_receiving_quality(supplier_code: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Supplier acceptance percentage, received and rejected quantities; not on-time delivery performance. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/receiving/supplier-quality', supplierCode=supplier_code, page=page, size=size)

    @mcp.tool()
    async def get_shipment_status_history(shipment_number: str | None = None, po_number: str | None = None, supplier_code: str | None = None, warehouse_code: str | None = None, new_status: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Shipment status history and actor attribution. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/receiving/shipment-history', shipmentNumber=shipment_number, poNumber=po_number, supplierCode=supplier_code, warehouseCode=warehouse_code, newStatus=new_status, page=page, size=size)

    @mcp.tool()
    async def get_inbound_outstanding_quantities(warehouse_code: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Outstanding and overdue inbound quantities by warehouse and SKU; do not add to open PO totals. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/receiving/outstanding-quantities', warehouseCode=warehouse_code, productSku=product_sku, page=page, size=size)

    @mcp.tool()
    async def list_receiving_outbox_status(event_type: str | None = None, status: str | None = None, receipt_number: str | None = None, shipment_number: str | None = None, po_number: str | None = None, supplier_code: str | None = None, warehouse_code: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Integration event status metadata; raw payload excluded. Optional filters are exact matches. Page is zero-based, size 1–100; inspect totalPages before claiming complete results."""
        return await run('/receiving/outbox-status', eventType=event_type, status=status, receiptNumber=receipt_number, shipmentNumber=shipment_number, poNumber=po_number, supplierCode=supplier_code, warehouseCode=warehouse_code, page=page, size=size)

    return SecurityMiddleware(mcp.streamable_http_app(), validator)


def main():
    load_dotenv(ROOT / '.env')
    secret = os.environ.get('ROLLINGSTONE_RECEIVING_MCP_CLIENT_SECRET','').strip()
    if not secret:
        raise SystemExit('Missing ROLLINGSTONE_RECEIVING_MCP_CLIENT_SECRET in .env')
    publisher = create_default_audit_publisher(audit_directory=str(ROOT / 'audit'), application_name=NAME,
        durable_write=True, fail_on_error=True)
    factory = AuditedHttpClientFactory(HttpAuditEngine(publisher))
    try:
        with OAuth2TokenClient(factory, client_id=NAME, client_secret=secret, issuer_uri=ISSUER) as exchanger:
            with KeycloakJwtValidator(factory, expected_audience=NAME, issuer_uri=ISSUER,
                allowed_authorized_parties=[AI_CLIENT], ai_employee_clients=[AI_CLIENT]) as validator:
                with factory.create_httpx_client(headers={'Accept-Encoding':'identity'}) as client:
                    app = create_app(factory, exchanger, validator, client)
                    uvicorn.run(app, host='127.0.0.1', port=9004, lifespan='on')
    finally:
        publisher.close()

if __name__ == '__main__':
    main()
