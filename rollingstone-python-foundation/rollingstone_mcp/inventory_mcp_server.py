"""Read-only Inventory MCP server, using the shared RollingStone security foundation."""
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
NAME = 'inventory-mcp'
AI_CLIENT = 'ai-procurement-employee'
ROLE = 'inventory.read'
SCOPE = 'access-inventory-mcp'
ISSUER = 'http://localhost:8080/realms/rollingstone-procurement'
API = 'http://localhost:8082/api/v1'
SUBJECT_TOKEN = ContextVar('inventory_subject_token', default=None)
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
        if not re.fullmatch(r'[A-Za-z0-9._-]{1,128}', correlation):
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
            pre = create_execution_context(actor_name='inventory-mcp-authentication',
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
    mcp = FastMCP(name='RollingStone Inventory MCP Server',
        instructions='Read-only inventory analytics. Results are paginated. Replenishment quantities are gross requirements, not approved purchase orders.',
        host='127.0.0.1', port=9002, streamable_http_path='/mcp',
        stateless_http=True, json_response=True)

    def query(path, warehouse_code=None, product_sku=None, page=0, size=20, from_date=None, to_date=None):
        token = SUBJECT_TOKEN.get()
        if not token:
            raise RuntimeError('Authenticated MCP execution required')
        if not 0 <= page <= 10000 or not 1 <= size <= 100:
            raise ValueError('Invalid page or size')
        params = {k:v for k,v in {'warehouseCode':warehouse_code, 'productSku':product_sku,
            'page':page,'size':size,'from':from_date,'to':to_date}.items() if v is not None}
        try:
            delegated = exchanger.exchange_token(subject_token=token, audience='inventory-api')
            response = client.get(API + path, params=params, headers={**get_context_headers(),
                'Authorization':delegated.get_authorization_header(), 'Accept-Encoding':'identity'})
            response.raise_for_status()
            result = response.json()
            if result.get('success') is not True or not isinstance(result.get('data',{}).get('items'),list):
                raise ValueError('Invalid Inventory API result')
            return result
        except Exception as exc:
            LOG.exception('Inventory query failed: %s', type(exc).__name__)
            raise RuntimeError('Inventory query failed; consult correlated audit journal') from None

    async def run(path, **kwargs):
        return await anyio.to_thread.run_sync(lambda: query(path, **kwargs))

    @mcp.tool()
    async def list_products(product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """List product master data, SKU, category, unit of measure and status. Optional exact SKU filter."""
        return await run('/products', product_sku=product_sku,page=page,size=size)

    @mcp.tool()
    async def list_warehouses(warehouse_code: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """List warehouse master data, location, time zone and status. Optional exact warehouse code."""
        return await run('/warehouses',warehouse_code=warehouse_code,page=page,size=size)

    @mcp.tool()
    async def list_inventory_balances(warehouse_code: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Current on-hand, reserved, quarantined and available quantities. Optional exact warehouse/SKU filters; page is zero-based, size 1–100. Inspect totalPages before claiming complete results."""
        return await run('/inventory/balances', warehouse_code=warehouse_code, product_sku=product_sku, page=page, size=size)

    @mcp.tool()
    async def get_inventory_availability(warehouse_code: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Available inventory by warehouse and SKU. Optional exact warehouse/SKU filters; page is zero-based, size 1–100. Inspect totalPages before claiming complete results."""
        return await run('/inventory/availability', warehouse_code=warehouse_code, product_sku=product_sku, page=page, size=size)

    @mcp.tool()
    async def list_inventory_reservations(warehouse_code: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Reservation records and statuses, including expiry. Optional exact warehouse/SKU filters; page is zero-based, size 1–100. Inspect totalPages before claiming complete results."""
        return await run('/inventory/reservations', warehouse_code=warehouse_code, product_sku=product_sku, page=page, size=size)

    @mcp.tool()
    async def list_inventory_transactions(warehouse_code: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20, from_date: str | None = None, to_date: str | None = None) -> dict[str, Any]:
        """Historical stock movements. Optional inclusive ISO date filters YYYY-MM-DD. Optional exact warehouse/SKU filters; page is zero-based, size 1–100. Inspect totalPages before claiming complete results."""
        return await run('/inventory/transactions', warehouse_code=warehouse_code, product_sku=product_sku, page=page, size=size, from_date=from_date, to_date=to_date)

    @mcp.tool()
    async def get_daily_demand(warehouse_code: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20, from_date: str | None = None, to_date: str | None = None) -> dict[str, Any]:
        """Historical daily requested and fulfilled demand. Optional inclusive ISO date filters YYYY-MM-DD. Optional exact warehouse/SKU filters; page is zero-based, size 1–100. Inspect totalPages before claiming complete results."""
        return await run('/inventory/demand', warehouse_code=warehouse_code, product_sku=product_sku, page=page, size=size, from_date=from_date, to_date=to_date)

    @mcp.tool()
    async def get_demand_summary(warehouse_code: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Demand summary for the previous 30 complete calendar days. Missing rows do not imply zero demand. Optional exact warehouse/SKU filters; page is zero-based, size 1–100. Inspect totalPages before claiming complete results."""
        return await run('/inventory/demand-summary', warehouse_code=warehouse_code, product_sku=product_sku, page=page, size=size)

    @mcp.tool()
    async def list_replenishment_policies(warehouse_code: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Safety stock, reorder points, target quantities, order multiples and lead times. Optional exact warehouse/SKU filters; page is zero-based, size 1–100. Inspect totalPages before claiming complete results."""
        return await run('/inventory/replenishment-policies', warehouse_code=warehouse_code, product_sku=product_sku, page=page, size=size)

    @mcp.tool()
    async def get_replenishment_candidates(warehouse_code: str | None = None, product_sku: str | None = None, page: int = 0, size: int = 20) -> dict[str, Any]:
        """Critical and reorder stock positions, days of cover and gross replenishment quantities. Not net of open purchase orders or inbound shipments. Optional exact warehouse/SKU filters; page is zero-based, size 1–100. Inspect totalPages before claiming complete results."""
        return await run('/inventory/replenishment-candidates', warehouse_code=warehouse_code, product_sku=product_sku, page=page, size=size)

    return SecurityMiddleware(mcp.streamable_http_app(), validator)


def main():
    load_dotenv(ROOT / '.env')
    secret = os.environ.get('ROLLINGSTONE_INVENTORY_MCP_CLIENT_SECRET','').strip()
    if not secret:
        raise SystemExit('Missing ROLLINGSTONE_INVENTORY_MCP_CLIENT_SECRET in .env')
    publisher = create_default_audit_publisher(audit_directory=str(ROOT / 'audit'), application_name=NAME,
        durable_write=True, fail_on_error=True)
    factory = AuditedHttpClientFactory(HttpAuditEngine(publisher))
    try:
        with OAuth2TokenClient(factory, client_id=NAME, client_secret=secret, issuer_uri=ISSUER) as exchanger:
            with KeycloakJwtValidator(factory, expected_audience=NAME, issuer_uri=ISSUER,
                allowed_authorized_parties=[AI_CLIENT], ai_employee_clients=[AI_CLIENT]) as validator:
                with factory.create_httpx_client(headers={'Accept-Encoding':'identity'}) as client:
                    app = create_app(factory, exchanger, validator, client)
                    uvicorn.run(app, host='127.0.0.1', port=9002, lifespan='on')
    finally:
        publisher.close()

if __name__ == '__main__':
    main()
