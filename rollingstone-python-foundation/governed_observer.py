"""Production-boundary POC: governed Step 107 observer, no purchasing or LLM operations.
Uses the original secured employee-runtime endpoints and existing Alex MCP identity.
"""
import asyncio
import json
import os
import signal
import stat
import threading
import time
from pathlib import Path
from uuid import UUID

from rollingstone_governance.runtime_budget import Ledger, Guard

ROOT=Path(__file__).resolve().parent
HOME=Path.home()/'.rollingstone'/'governed-observer'
CONFIG=HOME/'ledger.json'
DB='rollingstone_governed_observer'
USER='rollingstone_observer_gov'
TOOL='inventory:get_replenishment_candidates'
API='http://127.0.0.1:8085/api/v1/employee-runtime'


def read_config(path=CONFIG):
    meta=path.lstat()
    if not stat.S_ISREG(meta.st_mode) or meta.st_uid!=os.getuid() or meta.st_mode&0o077:
        raise RuntimeError('Governance credential must be a private regular file owned by the operator')
    cfg=json.loads(path.read_text())
    if cfg.get('database')!=DB or cfg.get('user')!=USER or not isinstance(cfg.get('password'),str) or not cfg['password']:
        raise RuntimeError('Invalid observer ledger configuration')
    return cfg


def connector(cfg):
    import mysql.connector
    return lambda:mysql.connector.connect(host='127.0.0.1',port=3306,user=cfg['user'],password=cfg['password'],database=cfg['database'],connection_timeout=10)


def policy_enabled(connect):
    db=connect()
    try:
        cur=db.cursor();cur.execute("SELECT enabled FROM governance_runtime_policy WHERE employee_code='AI-EMP-001'");row=cur.fetchone();cur.close()
        if row is None: raise RuntimeError('Observer governance policy missing')
        return bool(row[0])
    finally: db.close()


def valid_claim(run):
    if run.get('responsibility')!='SHORTAGE_MONITOR' or str(UUID(run['runCode']))!=run['runCode'] or not isinstance(run.get('correlationId'),str) or type(run.get('fencingToken')) is not int or run['fencingToken']<1 or type(run.get('leaseSeconds')) is not int or not 21<=run['leaseSeconds']<=120:
        raise ValueError('Unexpected Step 107 claim')


def execute_claim(run,ledger,observe,complete):
    """Only a successful metered observation can become a successful runtime checkpoint."""
    valid_claim(run)
    gid=None;success=False;evidence=None
    try:
        gid=ledger.start(run['correlationId']);guard=Guard(ledger,gid)
        result=asyncio.run(asyncio.wait_for(guard.tool(TOOL,observe),timeout=min(80,run['leaseSeconds']-20)))
        if result.get('tool')!='get_replenishment_candidates' or result.get('toolCalls')!=1 or result.get('llmCalls')!=0 or result.get('llmCostUsd')!=0 or not isinstance(result.get('items'),list):
            raise RuntimeError('Unexpected observation evidence')
        if result.get('purchases',0)!=0: raise RuntimeError('Unexpected purchasing evidence')
        evidence={**result,'governanceRunId':gid,'purchases':0,'correlationId':run['correlationId']};success=True
    except Exception as exc:
        evidence={'error':type(exc).__name__,'governanceRunId':gid,'purchases':0,'llmCalls':0}
        print('Governed observation denied or failed:',type(exc).__name__,flush=True)
    if gid is not None:
        try:
            state=ledger.finish(gid,success)
            if state!='SUCCEEDED': success=False
        except Exception as exc:
            success=False;evidence={'error':'GOVERNANCE_SETTLEMENT_FAILED','governanceRunId':gid,'purchases':0,'llmCalls':0}
            print('Governance completion failed:',type(exc).__name__,flush=True)
    if not success: evidence={**(evidence or {}),'error':(evidence or {}).get('error','GOVERNANCE_FAILED')}
    result=complete(run,success,evidence)
    if result.get('status')!=('SUCCEEDED' if success else 'FAILED'): raise RuntimeError('Runtime completion mismatch')
    return result,evidence


def main():
    from dotenv import load_dotenv
    from alex_autonomous_worker import observe
    from rollingstone_common.execution_context import ActorType,create_execution_context,execution_scope,get_context_headers
    from rollingstone_http.audit_engine import HttpAuditEngine
    from rollingstone_http.audited_transport import AuditedHttpClientFactory
    from rollingstone_governance.event_publisher import create_default_audit_publisher
    from rollingstone_security.oauth2_token_client import OAuth2TokenClient
    load_dotenv(ROOT/'.env'); secret=os.environ.get('ROLLINGSTONE_AI_CLIENT_SECRET')
    if not secret: raise RuntimeError('Existing Alex client secret missing')
    cfg=json.loads((Path.home()/'.rollingstone/ai-employee-runtime.json').read_text())
    if cfg.get('client_id')!='ai-employee-runtime-client' or cfg.get('issuer')!='http://localhost:8080/realms/rollingstone-procurement': raise RuntimeError('Unexpected runtime identity')
    connect=connector(read_config());ledger=Ledger(connect);policy_enabled(connect)
    stop=threading.Event()
    for s in (signal.SIGTERM,signal.SIGINT): signal.signal(s,lambda *_:stop.set())
    publisher=create_default_audit_publisher(audit_directory=str(HOME/'audit'),application_name='alex-governed-observer',console_enabled=False,file_enabled=True,memory_enabled=False,durable_write=True,fail_on_error=True)
    factory=AuditedHttpClientFactory(HttpAuditEngine(publisher))
    last=0.0
    try:
        with OAuth2TokenClient(factory,client_id=cfg['client_id'],client_secret=cfg['client_secret'],issuer_uri=cfg['issuer']) as runtime, OAuth2TokenClient(factory,client_id='ai-procurement-employee',client_secret=secret) as alex, factory.create_httpx_client(timeout=15) as http:
            def post(path,body=None):
                token=runtime.get_client_credentials_token()
                response=http.post(API+path,json=body,headers={**get_context_headers(),'Authorization':token.get_authorization_header()});response.raise_for_status()
                data=response.json()
                if data.get('success') is not True: raise RuntimeError('Employee runtime API failed')
                return data['data']
            def complete(run,success,evidence): return post('/'+run['runCode']+'/complete',{'fencingToken':run['fencingToken'],'success':success,'result':evidence})
            print('Governed operational observer ready; no writes or LLM calls',flush=True)
            while not stop.is_set():
                try:
                    if not policy_enabled(connect):
                        if time.monotonic()-last>=30: print('Heartbeat: observer suspended; no new claims',flush=True);last=time.monotonic()
                        stop.wait(5);continue
                    with execution_scope(create_execution_context(actor_name='Alex governed runtime',actor_type=ActorType.SYSTEM,application_name=cfg['client_id'])): run=post('/claim')
                    if run:
                        ctx=create_execution_context(actor_name='Alex',actor_type=ActorType.AI_EMPLOYEE,application_name='ai-procurement-employee',correlation_id=run['correlationId'])
                        with execution_scope(ctx): result,evidence=execute_claim(run,ledger,lambda:observe(factory,alex),complete)
                        print(json.dumps({'run':run['runCode'],'correlation':run['correlationId'],'status':result['status'],'governanceRunId':evidence.get('governanceRunId'),'totalElements':evidence.get('totalElements'),'purchases':0,'llmCalls':0}),flush=True)
                    elif time.monotonic()-last>=30:
                        print('Heartbeat: governed observer reachable; waiting for Quartz',flush=True);last=time.monotonic()
                except Exception as exc:
                    # Do not expose token responses, connection credentials or full HTTP exceptions.
                    print('Observer poll error:',type(exc).__name__,flush=True)
                stop.wait(5)
    finally: publisher.close()

if __name__=='__main__': main()
