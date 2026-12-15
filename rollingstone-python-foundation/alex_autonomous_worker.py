"""Poll secured runtime API; execute exactly one read-only inventory MCP tool per run."""
import asyncio, json, os, time
from contextlib import AsyncExitStack
from pathlib import Path
from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from rollingstone_common.execution_context import ActorType, create_execution_context, execution_scope, get_context_headers
from rollingstone_http.audit_engine import HttpAuditEngine
from rollingstone_http.audited_transport import AuditedHttpClientFactory
from rollingstone_governance.event_publisher import create_default_audit_publisher
from rollingstone_security.oauth2_token_client import OAuth2TokenClient
ROOT=Path(__file__).resolve().parent
API='http://127.0.0.1:8085/api/v1/employee-runtime'
TOOL='get_replenishment_candidates'

def normalize(result):
    if result.isError: raise RuntimeError('MCP tool failure')
    data=result.structuredContent
    if data is None:
        if len(result.content)!=1 or not hasattr(result.content[0],'text'): raise RuntimeError('Unexpected MCP content')
        data=json.loads(result.content[0].text)
    data=data.get('result',data)
    if data.get('success') is not True: raise RuntimeError('Inventory API failure')
    page=data['data']; items=page['items']; total=page['totalElements']
    if not isinstance(items,list) or len(items)>20 or not isinstance(total,int) or total<len(items): raise RuntimeError('Invalid inventory page')
    evidence={'tool':TOOL,'items':items,'totalElements':total,'totalPages':page['totalPages'],'page':0,'coverage':'first page only','llmCalls':0,'toolCalls':1,'llmCostUsd':0}
    if len(json.dumps(evidence))>90000: raise RuntimeError('Evidence too large')
    return evidence

async def observe(factory, token_client):
    token=await asyncio.to_thread(token_client.get_client_credentials_token,scope='access-inventory-mcp')
    async with AsyncExitStack() as stack:
        read,write,_=await stack.enter_async_context(streamablehttp_client(url='http://127.0.0.1:9002/mcp',headers={**get_context_headers(),'Authorization':token.get_authorization_header(),'Accept-Encoding':'identity'},httpx_client_factory=factory.create_mcp_http_client))
        session=await stack.enter_async_context(ClientSession(read,write));await session.initialize()
        tools=await session.list_tools()
        if TOOL not in {t.name for t in tools.tools}: raise RuntimeError('Required tool missing')
        return normalize(await session.call_tool(TOOL,arguments={'page':0,'size':20}))

def main():
    load_dotenv(ROOT/'.env')
    secret=os.environ.get('ROLLINGSTONE_AI_CLIENT_SECRET')
    if not secret: raise SystemExit('Existing Alex client secret missing')
    cfg=json.loads((Path.home()/'.rollingstone/ai-employee-runtime.json').read_text())
    publisher=create_default_audit_publisher(audit_directory=str(ROOT/'audit'),application_name='alex-autonomous-worker',console_enabled=False,file_enabled=True,memory_enabled=False,durable_write=True,fail_on_error=True)
    factory=AuditedHttpClientFactory(HttpAuditEngine(publisher))
    try:
        with OAuth2TokenClient(factory,client_id=cfg['client_id'],client_secret=cfg['client_secret'],issuer_uri=cfg['issuer']) as runtime, OAuth2TokenClient(factory,client_id='ai-procurement-employee',client_secret=secret) as alex, factory.create_httpx_client(timeout=15) as http:
            def post(path,body=None):
                token=runtime.get_client_credentials_token()
                response=http.post(API+path,json=body,headers={**get_context_headers(),'Authorization':token.get_authorization_header()}); response.raise_for_status()
                data=response.json()
                if data.get('success') is not True: raise RuntimeError('Runtime API failed')
                return data['data']
            print('Alex worker ready; polling every 5 seconds',flush=True)
            last_heartbeat=0.0
            while True:
                try:
                    with execution_scope(create_execution_context(actor_name='Alex runtime',actor_type=ActorType.SYSTEM,application_name=cfg['client_id'])): run=post('/claim')
                    if not run and time.monotonic()-last_heartbeat>=30:
                        print('Heartbeat: runtime reachable; no queued assignment',flush=True)
                        last_heartbeat=time.monotonic()
                    if run:
                        print('Claimed '+run['runCode']+' correlation='+run['correlationId'],flush=True)
                        ctx=create_execution_context(actor_name='Alex',actor_type=ActorType.AI_EMPLOYEE,application_name='ai-procurement-employee',correlation_id=run['correlationId'])
                        with execution_scope(ctx):
                            try:
                                if run['responsibility']!='SHORTAGE_MONITOR': raise RuntimeError('Handler denied')
                                print('Invoking Inventory MCP: '+TOOL,flush=True)
                                evidence=asyncio.run(asyncio.wait_for(observe(factory,alex),timeout=min(80,run['leaseSeconds']-20)))
                                print('Inventory result: '+str(evidence['totalElements'])+' total candidates; '+str(len(evidence['items']))+' retrieved',flush=True)
                                success=True
                            except Exception as exc:
                                evidence={'error':type(exc).__name__};success=False
                                print('Inventory handler failed: '+type(exc).__name__,flush=True)
                            completed=post('/'+run['runCode']+'/complete',{'fencingToken':run['fencingToken'],'success':success,'result':evidence})
                            print(json.dumps({'run':run['runCode'],'correlation':run['correlationId'],'status':completed['status'],'totalElements':evidence.get('totalElements'),'llmCalls':0}),flush=True)
                except Exception as exc:
                    response=getattr(exc,'response',None)
                    print('Runtime error: '+type(exc).__name__,flush=True)
                    if response is not None:
                        print('HTTP status:',response.status_code,'path:',response.request.url.path,'correlation:',response.headers.get('X-Correlation-ID'),flush=True)
                    # Never print token responses or credential-bearing exception URLs.
                time.sleep(5)
    except KeyboardInterrupt: pass
    finally: publisher.close()
if __name__=='__main__': main()
