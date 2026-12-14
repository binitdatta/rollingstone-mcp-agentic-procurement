import asyncio
import os
from pathlib import Path
from uuid import uuid4
import httpx
from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from rollingstone_common.execution_context import ActorType, create_execution_context, execution_scope, get_context_headers
from rollingstone_http.audit_engine import HttpAuditEngine
from rollingstone_http.audited_transport import AuditedHttpClientFactory
from rollingstone_governance.event_publisher import create_default_audit_publisher
from rollingstone_security.oauth2_token_client import OAuth2TokenClient

URL='http://127.0.0.1:9004/mcp'
EXPECTED={'list_inbound_shipments': 24, 'list_inbound_shipment_lines': None, 'list_open_inbound_lines': None, 'list_overdue_shipments': None, 'list_advance_shipment_notices': None, 'list_goods_receipts': None, 'list_goods_receipt_lines': None, 'list_quality_inspections': None, 'list_quality_inspection_lines': None, 'list_receiving_discrepancies': None, 'list_open_receiving_discrepancies': None, 'get_supplier_receiving_quality': None, 'get_shipment_status_history': None, 'get_inbound_outstanding_quantities': None, 'list_receiving_outbox_status': None}

async def validate(factory, token):
    async with streamablehttp_client(url=URL,headers={**get_context_headers(),'Authorization':f'Bearer {token}',
        'Accept-Encoding':'identity'},httpx_client_factory=factory.create_mcp_http_client) as (read,write,_):
        async with ClientSession(read,write) as session:
            init=await session.initialize()
            print('PASS: MCP initialized',init.protocolVersion)
            tools=await session.list_tools()
            assert {t.name for t in tools.tools} == set(EXPECTED)
            print('PASS: All fifteen receiving tools discovered')
            for name,count in EXPECTED.items():
                result=await session.call_tool(name,arguments={'size':1})
                assert not result.isError, f'{name}: {result.content}'
                payload=result.structuredContent
                assert isinstance(payload,dict),name
                if 'result' in payload: payload=payload['result']
                assert payload['success'] is True,name
                data=payload['data']
                assert len(data['items'])<=1,name
                if count is not None: assert data['totalElements']==count, (name,data['totalElements'],count)
                print(f'PASS: {name}: {data["totalElements"]} records')

def main():
    root=Path(__file__).resolve().parent
    load_dotenv(root/'.env')
    secret=os.environ.get('ROLLINGSTONE_AI_CLIENT_SECRET','').strip()
    if not secret: raise SystemExit('Missing AI client secret in .env')
    publisher=create_default_audit_publisher(audit_directory=str(root/'audit'),application_name='receiving-mcp-validation',memory_enabled=True,durable_write=True,fail_on_error=True)
    factory=AuditedHttpClientFactory(HttpAuditEngine(publisher))
    context=create_execution_context(actor_name='Alex',actor_type=ActorType.AI_EMPLOYEE,application_name='ai-procurement-employee',correlation_id=f'receiving-mcp-test-{uuid4()}')
    try:
        with execution_scope(context):
            with httpx.Client(trust_env=False,timeout=10) as client:
                response=client.post(URL,json={'jsonrpc':'2.0','id':1,'method':'tools/list'},headers={'Accept':'application/json, text/event-stream'})
                assert response.status_code==401,response.status_code
                print('PASS: Anonymous MCP access denied')
            with OAuth2TokenClient(factory,client_id='ai-procurement-employee',client_secret=secret) as client:
                token=client.get_client_credentials_token(scope='access-receiving-mcp')
                asyncio.run(validate(factory,token.get_access_token()))
        print('Correlation ID:',context.correlation_id)
        print('RECEIVING MCP VALIDATION PASSED')
    finally:
        publisher.close()

if __name__=='__main__': main()
