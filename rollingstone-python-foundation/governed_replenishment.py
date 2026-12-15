"""Opt-in governance adapter for the validated Step 108 live read-only assessment."""
import asyncio, json, os
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from contextlib import AsyncExitStack
from uuid import uuid4
from types import SimpleNamespace
from alex_replenishment import Reader, gather
from rollingstone_governance.runtime_budget import Guard

REQUIRED={'inventory':(9002,{'get_replenishment_candidates','list_replenishment_policies','get_inventory_availability'}),'supplier':(9001,{'list_suppliers'}),'procurement':(9003,{'list_open_purchase_order_lines','list_purchase_order_lines','list_purchase_orders','get_procurement_budgets','list_requisition_lines'}),'receiving':(9004,{'list_open_inbound_lines','list_open_receiving_discrepancies'})}
READ_TOOLS=sorted(f'{domain}:{tool}' for domain,(_,tools) in REQUIRED.items() for tool in tools)

class GovernedReader(Reader):
    def __init__(self,sessions,guard): super().__init__(sessions); self.guard=guard
    async def call(self,domain,tool,args):
        parent=super().call
        return await self.guard.tool(domain+':'+tool,lambda:parent(domain,tool,args))

async def live(args,factory,token_client,headers,guard):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    async with AsyncExitStack() as stack:
        sessions={}
        for domain,(port,tools) in REQUIRED.items():
            token=await asyncio.to_thread(token_client.get_client_credentials_token,scope=f'access-{domain}-mcp')
            read,write,_=await stack.enter_async_context(streamablehttp_client(url=f'http://127.0.0.1:{port}/mcp',headers={**headers,'Authorization':token.get_authorization_header(),'Accept-Encoding':'identity'},httpx_client_factory=factory.create_mcp_http_client))
            session=await stack.enter_async_context(ClientSession(read,write)); await session.initialize()
            catalog=await session.list_tools()
            if getattr(catalog,'nextCursor',None) or not tools.issubset({t.name for t in catalog.tools}): raise RuntimeError('Required tools missing: '+domain)
            sessions[domain]=session
        return await gather(GovernedReader(sessions,guard),args.warehouse,args.sku,args.currency,datetime.now(ZoneInfo('America/Chicago')).date())

def run(ledger,warehouse='DC-ATL',sku='SKU-10003',currency='USD'):
    from dotenv import load_dotenv
    from rollingstone_common.execution_context import ActorType,create_execution_context,execution_scope,get_context_headers
    from rollingstone_http.audit_engine import HttpAuditEngine
    from rollingstone_http.audited_transport import AuditedHttpClientFactory
    from rollingstone_governance.event_publisher import create_default_audit_publisher
    from rollingstone_security.oauth2_token_client import OAuth2TokenClient
    root=Path(__file__).resolve().parent; load_dotenv(root/'.env')
    secret=os.environ.get('ROLLINGSTONE_AI_CLIENT_SECRET')
    if not secret: raise RuntimeError('Existing Alex client secret missing')
    correlation='alex-governed-'+str(uuid4()); run_id=ledger.start(correlation); publisher=None; success=False
    try:
        publisher=create_default_audit_publisher(audit_directory=str(root/'audit'),application_name='alex-governed-replenishment',console_enabled=False,file_enabled=True,memory_enabled=False,durable_write=True,fail_on_error=True)
        factory=AuditedHttpClientFactory(HttpAuditEngine(publisher))
        with execution_scope(create_execution_context(actor_name='Alex',actor_type=ActorType.AI_EMPLOYEE,application_name='ai-procurement-employee',correlation_id=correlation)):
            with OAuth2TokenClient(factory,client_id='ai-procurement-employee',client_secret=secret) as client:
                report=asyncio.run(asyncio.wait_for(live(SimpleNamespace(warehouse=warehouse,sku=sku,currency=currency),factory,client,get_context_headers(),Guard(ledger,run_id)),timeout=120))
        report.update(correlationId=correlation,observedAt=datetime.now(timezone.utc).isoformat(),governanceRunId=run_id)
        success=True
    finally:
        try:
            if publisher: publisher.close()
        except BaseException:
            success=False; raise
        finally: status=ledger.finish(run_id,success)
    if status!='SUCCEEDED': raise RuntimeError('Governance run did not succeed')
    return report
