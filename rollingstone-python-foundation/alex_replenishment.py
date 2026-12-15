"""Step 108 live acceptance: one SKU/warehouse, four MCP domains, no writes."""
import argparse, asyncio, json, os, sys
from contextlib import AsyncExitStack
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo
from replenishment_engine import assess

class Reader:
    def __init__(self,sessions): self.sessions=sessions; self.calls=[]
    async def call(self,domain,tool,args):
        if len(self.calls)>=20: raise RuntimeError('20-tool limit exceeded; assessment incomplete')
        self.calls.append({'domain':domain,'tool':tool,'arguments':args})
        result=await self.sessions[domain].call_tool(tool,arguments=args)
        if result.isError: raise RuntimeError('MCP error: '+tool)
        data=result.structuredContent
        if data is None:
            if len(result.content)!=1 or not hasattr(result.content[0],'text'): raise RuntimeError('Unexpected MCP content')
            data=json.loads(result.content[0].text)
        data=data.get('result',data)
        if data.get('success') is not True: raise RuntimeError('API failed: '+tool)
        page=data['data']
        if len(json.dumps(page))>500000: raise RuntimeError('Response too large')
        print('PASS:',domain,tool,'page',page['page'],'rows',len(page['items']),flush=True)
        return page
    async def pages(self,domain,tool,**filters):
        rows=[]; total=None; count=None; page=0
        while True:
            result=await self.call(domain,tool,{**filters,'page':page,'size':100})
            if result['page']!=page or result['size']!=100: raise RuntimeError('Unexpected page metadata')
            if total is None: total=result['totalElements']; count=result['totalPages']
            if total!=result['totalElements'] or count!=result['totalPages']: raise RuntimeError('Pagination changed')
            if count!=(total+99)//100 or len(result['items'])!=min(100,max(0,total-page*100)): raise RuntimeError('Incomplete page')
            rows.extend(result['items']); page+=1
            if page>=count: break
        return rows

def one(rows,label):
    if len(rows)!=1: raise RuntimeError(label+' must have exactly one record')
    return rows[0]

async def gather(reader,warehouse,sku,currency,as_of):
    f={'warehouse_code':warehouse,'product_sku':sku}
    c=one(await reader.pages('inventory','get_replenishment_candidates',**f),'candidate')
    p=one(await reader.pages('inventory','list_replenishment_policies',**f),'policy')
    a=one(await reader.pages('inventory','get_inventory_availability',**f),'availability')
    pos=await reader.pages('procurement','list_open_purchase_order_lines',**f)
    inbound=await reader.pages('receiving','list_open_inbound_lines',**f)
    disc=await reader.pages('receiving','list_open_receiving_discrepancies',**f)
    suppliers=await reader.call('supplier','list_suppliers',{})
    complete=suppliers['page']==0 and len(suppliers['items'])==suppliers['totalElements']
    lines=await reader.pages('procurement','list_purchase_order_lines',**f)
    orders=await reader.pages('procurement','list_purchase_orders',warehouse_code=warehouse)
    budgets=await reader.pages('procurement','get_procurement_budgets',warehouse_code=warehouse,currency=currency)
    reqs=await reader.pages('procurement','list_requisition_lines',**f)
    report=assess(c,p,a,pos,inbound,disc,suppliers['items'],lines,orders,budgets,reqs,as_of=as_of,currency=currency,supplier_complete=complete)
    report['toolCalls']=len(reader.calls); report['sourceCalls']=reader.calls
    report['evidence']={'candidate':c,'policy':p,'availability':a,'openPoLines':pos,'inboundLines':inbound,'discrepancies':disc,'supplierPage':suppliers,'historicalPoLines':lines,'poHeaders':orders,'budgets':budgets,'requisitionLines':reqs}
    return report

async def live(args,factory,token_client,headers):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    required={'inventory':(9002,{'get_replenishment_candidates','list_replenishment_policies','get_inventory_availability'}),'supplier':(9001,{'list_suppliers'}),'procurement':(9003,{'list_open_purchase_order_lines','list_purchase_order_lines','list_purchase_orders','get_procurement_budgets','list_requisition_lines'}),'receiving':(9004,{'list_open_inbound_lines','list_open_receiving_discrepancies'})}
    async with AsyncExitStack() as stack:
        sessions={}
        for domain,(port,tools) in required.items():
            token=await asyncio.to_thread(token_client.get_client_credentials_token,scope=f'access-{domain}-mcp')
            read,write,_=await stack.enter_async_context(streamablehttp_client(url=f'http://127.0.0.1:{port}/mcp',headers={**headers,'Authorization':token.get_authorization_header(),'Accept-Encoding':'identity'},httpx_client_factory=factory.create_mcp_http_client))
            session=await stack.enter_async_context(ClientSession(read,write)); await session.initialize()
            catalog=await session.list_tools()
            if getattr(catalog,'nextCursor',None) or not tools.issubset({t.name for t in catalog.tools}): raise RuntimeError('Required tools missing: '+domain)
            sessions[domain]=session
        return await gather(Reader(sessions),args.warehouse,args.sku,args.currency,datetime.now(ZoneInfo('America/Chicago')).date())

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--warehouse',default='DC-ATL'); parser.add_argument('--sku',default='SKU-10003'); parser.add_argument('--currency',default='USD'); args=parser.parse_args()
    from dotenv import load_dotenv
    from rollingstone_common.execution_context import ActorType,create_execution_context,execution_scope,get_context_headers
    from rollingstone_http.audit_engine import HttpAuditEngine
    from rollingstone_http.audited_transport import AuditedHttpClientFactory
    from rollingstone_governance.event_publisher import create_default_audit_publisher
    from rollingstone_security.oauth2_token_client import OAuth2TokenClient
    root=Path(__file__).resolve().parent; load_dotenv(root/'.env')
    secret=os.environ.get('ROLLINGSTONE_AI_CLIENT_SECRET')
    if not secret: raise SystemExit('Existing Alex client secret missing')
    correlation='alex-replenishment-'+str(uuid4())
    publisher=create_default_audit_publisher(audit_directory=str(root/'audit'),application_name='alex-replenishment',console_enabled=False,file_enabled=True,memory_enabled=False,durable_write=True,fail_on_error=True)
    factory=AuditedHttpClientFactory(HttpAuditEngine(publisher))
    try:
        with execution_scope(create_execution_context(actor_name='Alex',actor_type=ActorType.AI_EMPLOYEE,application_name='ai-procurement-employee',correlation_id=correlation)):
            with OAuth2TokenClient(factory,client_id='ai-procurement-employee',client_secret=secret) as client:
                report=asyncio.run(asyncio.wait_for(live(args,factory,client,get_context_headers()),timeout=120))
        report['correlationId']=correlation; report['observedAt']=datetime.now(timezone.utc).isoformat()
    finally: publisher.close()
    output=Path.home()/'.rollingstone'/'replenishment'; output.mkdir(mode=0o700,parents=True,exist_ok=True)
    path=output/(correlation+'.json')
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as file: json.dump(report,file,indent=2,allow_nan=False)
    print(json.dumps({k:v for k,v in report.items() if k not in ('evidence','sourceCalls')},indent=2,allow_nan=False))
    print('Evidence:',path)
    print('PASS: LIVE READ-ONLY REPLENISHMENT ASSESSMENT (not purchase authorization)')

if __name__=='__main__':
    try: main()
    except Exception as exc:
        print('FAIL: '+type(exc).__name__+': '+(str(exc) if isinstance(exc,(ValueError,RuntimeError,KeyError)) else 'consult correlated audit journal'),file=sys.stderr)
        sys.exit(1)
