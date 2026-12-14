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

URL='http://127.0.0.1:9003/mcp'
EXPECTED={'list_purchase_orders': 56, 'list_purchase_order_lines': 83, 'get_purchase_order_history': None, 'list_open_purchase_order_lines': None, 'get_procurement_budgets': 4, 'list_pending_approvals': None, 'list_approval_policies': 2, 'list_purchase_requisitions': None, 'list_requisition_lines': None, 'list_approval_requests': None, 'list_approval_history': None, 'get_outstanding_quantities': None, 'get_supplier_purchasing_history': None}

async def validate(factory, token):
    async with streamablehttp_client(url=URL,headers={**get_context_headers(),'Authorization':f'Bearer {token}',
        'Accept-Encoding':'identity'},httpx_client_factory=factory.create_mcp_http_client) as (read,write,_):
        async with ClientSession(read,write) as session:
            init=await session.initialize()
            print('PASS: MCP initialized',init.protocolVersion)
            tools=await session.list_tools()
            assert {t.name for t in tools.tools} == set(EXPECTED)
            print('PASS: All thirteen procurement tools discovered')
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
    publisher=create_default_audit_publisher(audit_directory=str(root/'audit'),application_name='procurement-mcp-validation',memory_enabled=True,durable_write=True,fail_on_error=True)
    factory=AuditedHttpClientFactory(HttpAuditEngine(publisher))
    context=create_execution_context(actor_name='Alex',actor_type=ActorType.AI_EMPLOYEE,application_name='ai-procurement-employee',correlation_id=f'procurement-mcp-test-{uuid4()}')
    try:
        with execution_scope(context):
            with httpx.Client(trust_env=False,timeout=10) as client:
                response=client.post(URL,json={'jsonrpc':'2.0','id':1,'method':'tools/list'},headers={'Accept':'application/json, text/event-stream'})
                assert response.status_code==401,response.status_code
                print('PASS: Anonymous MCP access denied')
            with OAuth2TokenClient(factory,client_id='ai-procurement-employee',client_secret=secret) as client:
                token=client.get_client_credentials_token(scope='access-procurement-mcp')
                asyncio.run(validate(factory,token.get_access_token()))
        print('Correlation ID:',context.correlation_id)
        print('PROCUREMENT MCP VALIDATION PASSED')
    finally:
        publisher.close()

if __name__=='__main__': main()
