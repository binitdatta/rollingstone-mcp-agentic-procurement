"""Step 116 isolated Quartz / governance / procurement integration.
No operational database writes. No live sourcing offer inference, paid calls, or supplier transmission.
"""
import argparse
import asyncio
import io
import json
import math
import os
import re
import socket
import subprocess
import time
import zipfile
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from alex_purchase_workflow import Journal, CREATE, SUBMIT
from governed_replenishment import READ_TOOLS
from rollingstone_governance.runtime_budget import Ledger, Guard, Denied
from validate_procurement_transactions import ROOT, k, http, expected, require, check

PACKAGE = ROOT / 'step116-integration'
WRITE_TOOLS = ('procurement:create_purchase_requisition', 'procurement:submit_purchase_requisition', 'procurement:cancel_purchase_requisition')
PILOT_DB = re.compile(r'employee_step116_test_[0-9a-f]{10}\Z')
PROCUREMENT_DB = re.compile(r'procurement_step113_test_[0-9a-f]{10}\Z')
IDENTITY = re.compile(r'[A-Za-z0-9._:-]{1,150}\Z')


def parse_args(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--soak-hours', type=float, default=0, help='Additional read-only soak after purchasing acceptance (0 to 24 hours).')
    a=p.parse_args(argv)
    if not math.isfinite(a.soak_hours) or not 0<=a.soak_hours<=24 or 0<a.soak_hours<0.5:
        p.error('--soak-hours must be 0 or between 0.5 and 24')
    return a


def safe_db(name, pattern=PILOT_DB):
    if not isinstance(name,str) or pattern.fullmatch(name) is None:
        raise ValueError('Isolated database name required')
    return name


def durable_json(path, value):
    """Exclusive evidence files: no overwrites, no secret material."""
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f:
        json.dump(value,f,indent=2,default=str,allow_nan=False)
        f.write('\n'); f.flush(); os.fsync(f.fileno())


def quartz_ddl(jar):
    """Extract the official JDBC schema from the very Quartz binary being deployed."""
    with zipfile.ZipFile(jar) as boot:
        names=[n for n in boot.namelist() if re.fullmatch(r'BOOT-INF/lib/quartz-[0-9][^/]*\.jar',n)]
        if len(names)!=1: raise RuntimeError('Expected one embedded Quartz JAR')
        with zipfile.ZipFile(io.BytesIO(boot.read(names[0]))) as quartz:
            raw=quartz.read('org/quartz/impl/jdbcjobstore/tables_mysql_innodb.sql').decode('utf-8')
    # The official fresh-install script contains DROP TABLE statements. Remove them;
    # there is no reason to allow destructive DDL in a new isolated database.
    lines=[line for line in raw.splitlines() if not re.match(r'^\s*DROP\s+TABLE\b',line,re.I)]
    ddl='\n'.join(lines)+'\n'
    statements=re.sub(r'(?m)^\s*--.*$','',ddl)
    if re.search(r'(?:^|;)\s*(DROP|TRUNCATE|DELETE|USE|CREATE\s+DATABASE)\b',statements,re.I|re.M):
        raise RuntimeError('Unexpected destructive statement in Quartz installation script')
    tables=set(re.findall(r'\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(QRTZ_[A-Z_]+)\b',statements,re.I))
    if len(tables)!=11: raise RuntimeError('Unexpected Quartz schema table count')
    return ddl, sorted(tables)


def policy_projection(policy, tiers, subject):
    """Validate an explicitly activated administrative policy; no default authority."""
    if not IDENTITY.fullmatch(subject) or policy.get('status')!='ACTIVE' or policy.get('currency')!='USD' or policy.get('quantity_uom')!='EA':
        raise ValueError('Unsupported or inactive pilot policy')
    version=int(policy['policy_version'])
    if not 1<=version<=2**31-1 or len(tiers)!=4: raise ValueError('Invalid policy version or tiers')
    expected_roles=(None,'procurement.manager','procurement.director',None)
    expected_decisions=('AUTONOMOUS','HUMAN_APPROVAL','HUMAN_APPROVAL','BLOCK')
    amounts=[]; quantities=[]
    for i,t in enumerate(tiers):
        if t['tier_rank']!=i+1 or t['decision']!=expected_decisions[i] or t['required_approver_role']!=expected_roles[i]:
            raise ValueError('Unsupported authority hierarchy')
        if i==3:
            if t['max_order_value'] is not None or t['max_quantity'] is not None: raise ValueError('Invalid blocked tier')
            continue
        q=Decimal(str(t['max_quantity'])); a=Decimal(str(t['max_order_value']))
        if not q.is_finite() or not a.is_finite() or q!=q.to_integral_value() or not 0<q<=10**9 or not 0<a<=10**12 or a!=a.quantize(Decimal('0.01')):
            raise ValueError('Invalid authority thresholds')
        quantities.append(int(q)); amounts.append(a.quantize(Decimal('0.01')))
    if not quantities[0]<quantities[1]<quantities[2] or not amounts[0]<amounts[1]<amounts[2]:
        raise ValueError('Nonmonotonic authority thresholds')
    return dict(subject=subject,version=version,currency='USD',uom='EA',quantities=quantities,amounts=amounts,executive=False)


def validate_live_report(report, summary):
    if (report.get('authorization')!='NOT_AUTHORIZED' or report.get('purchases')!=0 or report.get('llmCalls')!=0
        or report.get('warehouseCode')!='DC-ATL' or report.get('productSku')!='SKU-10003'
        or summary.get('state')!='SUCCEEDED' or summary.get('correlation_id')!=report.get('correlationId')):
        raise RuntimeError('Live assessment or ledger invariant failed')
    calls=summary['calls']
    if not 0<len(calls)==report.get('toolCalls')<=20 or any(c['kind']!='TOOL' or c['target'] not in READ_TOOLS or c['state']!='SUCCEEDED' or c['actual_cost']!=0 for c in calls):
        raise RuntimeError('Live tool accounting mismatch')
    # Deliberately never infer a live purchase offer from a historical price.
    return {'status':'NOT_AUTHORIZED','reason':'NO_OPERATIONAL_ISSUANCE_AND_SOURCING_GRANT','quantity':report['conservativeRoundedQty'],'flags':report['flags']}


class LeaseGuard(Guard):
    def __init__(self,ledger,run,lease):
        super().__init__(ledger,run); self.lease=lease
    async def tool(self,target,fn):
        self.lease()
        async def checked():
            self.lease(); return await fn()
        return await super().tool(target,checked)
    def command(self,target,fn):
        self.lease()
        def checked():
            self.lease(); return fn()
        return super().command(target,checked)


class Pilot:
    def __init__(self,root_sql,jar,suffix,runtime,out,java_password,ledger_password):
        self.root_sql=root_sql; self.jar=Path(jar); self.suffix=suffix; self.runtime=runtime; self.out=out
        self.db=safe_db('employee_step116_test_'+suffix); self.user='e116_'+suffix; self.gov_user='g116_'+suffix
        self.java_password=java_password; self.ledger_password=ledger_password
        if not all(re.fullmatch(r'[A-Za-z0-9_-]{32,100}',x) for x in (java_password,ledger_password)):
            raise ValueError('Invalid generated pilot credential')
        self.created_db=False; self.ready=False; self.users=[]; self.proc=None; self.log=None
        self.base=None; self.token=None; self.token_time=0
        self.ledger=Ledger(self.connect)
    def sql(self,statement): return self.root_sql(statement,self.db)
    def connect(self):
        import mysql.connector
        return mysql.connector.connect(host='127.0.0.1',port=3306,user=self.gov_user,password=self.ledger_password,database=self.db,connection_timeout=10)
    def setup(self):
        self.root_sql('CREATE DATABASE `'+self.db+'` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;'); self.created_db=True
        for user,password in ((self.user,self.java_password),(self.gov_user,self.ledger_password)):
            self.root_sql(f"CREATE USER '{user}'@'localhost' IDENTIFIED BY '{password}';");self.users.append(user)
        for filename in ('ai_employee_db.sql','ai_employee_seed.sql'):
            data=(ROOT/'step105-foundation'/filename).read_text().replace('ai_employee_db',self.db)
            self.sql(data)
        ddl,tables=quartz_ddl(self.jar);self.sql(ddl)
        self.sql((ROOT/'step115-governance/schema.sql').read_text())
        account=f"'{self.user}'@'localhost'"
        grants=[f'GRANT SELECT ON `{self.db}`.* TO {account};']
        for t in ('execution_run','employee_outbox'):
            grants.append(f'GRANT INSERT, UPDATE ON `{self.db}`.`{t}` TO {account};')
        grants.append(f'GRANT INSERT ON `{self.db}`.`execution_checkpoint` TO {account};')
        for t in tables: grants.append(f'GRANT INSERT, UPDATE, DELETE ON `{self.db}`.`{t}` TO {account};')
        self.root_sql('\n'.join(grants))
        self.root_sql((ROOT/'step115-governance/grants.template.sql').read_text().replace('__DB__',self.db).replace('__USER__',self.gov_user))
        # Enable only the two isolated pilot responsibilities. All others remain disabled.
        self.sql("""
        INSERT INTO responsibility_definition(responsibility_code,name,description,handler_key,execution_mode,enabled)
          VALUES('LIVE_REPLENISHMENT','Live governed replenishment','Read-only four-domain assessment','live_replenishment','OBSERVE',TRUE);
        INSERT INTO employee_responsibility(employee_id,responsibility_id,enabled,configuration,max_runtime_seconds,max_attempts)
          SELECT e.id,r.id,TRUE,JSON_OBJECT('scope','LIVE_READ_ONLY','warehouse','DC-ATL','sku','SKU-10003'),240,1 FROM ai_employee e CROSS JOIN responsibility_definition r
          WHERE e.employee_code='AI-EMP-001' AND r.responsibility_code='LIVE_REPLENISHMENT';
        INSERT INTO execution_schedule(assignment_id,schedule_code,schedule_type,interval_seconds,time_zone,enabled)
          SELECT a.id,'ALEX-LIVE_REPLENISHMENT','INTERVAL',60,'America/Chicago',TRUE FROM employee_responsibility a JOIN responsibility_definition r ON r.id=a.responsibility_id WHERE r.responsibility_code='LIVE_REPLENISHMENT';
        UPDATE responsibility_definition SET enabled=TRUE WHERE responsibility_code='AUTONOMOUS_PURCHASE';
        UPDATE employee_responsibility a JOIN responsibility_definition r ON r.id=a.responsibility_id SET a.enabled=TRUE,a.max_runtime_seconds=240,a.configuration=JSON_OBJECT('scope','ISOLATED_SYNTHETIC_ONLY','writes_enabled',TRUE) WHERE r.responsibility_code='AUTONOMOUS_PURCHASE';
        UPDATE execution_schedule SET enabled=TRUE,interval_seconds=60 WHERE schedule_code='ALEX-AUTONOMOUS_PURCHASE';
        UPDATE ai_employee SET automation_enabled=TRUE WHERE employee_code='AI-EMP-001';
        UPDATE employee_execution_limit SET max_daily_runs=200,max_tool_calls=20;
        UPDATE authority_tier SET decision='BLOCK',required_approver_role=NULL WHERE tier_rank=4;
        UPDATE authority_policy SET status='ACTIVE',effective_from=UTC_TIMESTAMP(6),created_by='synthetic-step116-admin' WHERE status='DRAFT';
        INSERT INTO governance_runtime_policy VALUES ('AI-EMP-001',1,200,20,0,0,0,0,1);
        INSERT INTO governance_runtime_guard VALUES ('AI-EMP-001');
        """)
        for tool in (*READ_TOOLS,*WRITE_TOOLS): self.sql("INSERT INTO governance_runtime_tool VALUES ('AI-EMP-001','"+tool+"',1);")
        check(self.sql('SELECT COUNT(*) FROM v_employee_schedule WHERE configured_enabled=1')=='2','Exactly two isolated Quartz responsibilities enabled')
        self.ready=True
    def publish(self,proc_sql,actor):
        # Read administrative policy from its owning service database; publish only to isolated procurement.
        safe_db(proc_sql('SELECT DATABASE()'),PROCUREMENT_DB)
        raw=self.sql("SELECT JSON_OBJECT('status',status,'policy_version',policy_version,'currency',currency,'quantity_uom',quantity_uom) FROM authority_policy WHERE status='ACTIVE'")
        policy=json.loads(raw)
        raw=self.sql("SELECT JSON_OBJECT('tier_rank',tier_rank,'decision',decision,'max_order_value',max_order_value,'max_quantity',max_quantity,'required_approver_role',required_approver_role) FROM authority_tier ORDER BY tier_rank")
        projection=policy_projection(policy,[json.loads(line,parse_float=Decimal) for line in raw.splitlines()],actor['subject'])
        q=projection['quantities']; a=projection['amounts']; version=projection['version']; subject=projection['subject']
        proc_sql(f"INSERT INTO procurement_doa_policy(actor_subject,policy_version,currency,uom,autonomous_qty,autonomous_amount,manager_qty,manager_amount,director_qty,director_amount,executive_allowed,effective_from,enabled,approved_by,evidence_ref) VALUES('{subject}',{version},'USD','EA',{q[0]},{a[0]},{q[1]},{a[1]},{q[2]},{a[2]},0,UTC_DATE(),TRUE,'synthetic-step116-admin','STEP116-PUBLISHED-POLICY')")
        require(proc_sql(f"SELECT CONCAT(policy_version,':',autonomous_qty,':',autonomous_amount,':',manager_qty,':',manager_amount,':',director_qty,':',director_amount,':',executive_allowed) FROM procurement_doa_policy WHERE actor_subject='{subject}'")==f'{version}:{q[0]}:{a[0]}:{q[1]}:{a[1]}:{q[2]}:{a[2]}:0','Policy publication mismatch')
        durable_json(self.out/'published-policy.json',projection)
        check(True,'Active administrative authority policy published and verified in isolated procurement')
    def start(self):
        if self.proc is not None: raise RuntimeError('Pilot already started')
        if self.base is None:
            with socket.socket() as sock: sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            self.base=f'http://127.0.0.1:{port}'
        port=self.base.rsplit(':',1)[1]
        env=os.environ.copy();env.update(DB_URL=f'jdbc:mysql://localhost:3306/{self.db}?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true',DB_USER=self.user,DB_PASSWORD=self.java_password,KEYCLOAK_ISSUER=f'{k.BASE}/realms/{k.REALM}',SERVER_PORT=port)
        self.log=(self.out/'employee-service.log').open('a')
        self.proc=subprocess.Popen(['java','-jar',str(self.jar),'--spring.profiles.active=quartz','--server.address=127.0.0.1','--server.port='+port,'--rollingstone.employee.dispatch-enabled=true','--rollingstone.employee.probe-enabled=false','--rollingstone.employee.pilot-client='+self.runtime['client'],'--rollingstone.employee.pilot-subject='+self.runtime['subject'],'--management.tracing.enabled=false'],env=env,stdout=self.log,stderr=subprocess.STDOUT)
        for _ in range(75):
            require(self.proc.poll() is None,'Pilot employee service exited; see employee-service.log')
            try:
                if http(self.base,'GET','/actuator/health')[0]==200 and self.sql("SELECT COUNT(*) FROM QRTZ_TRIGGERS WHERE TRIGGER_GROUP='employee-pilot'")=='2': return
            except (ConnectionError,TimeoutError,OSError): pass
            time.sleep(1)
        raise RuntimeError('Pilot Quartz service did not become ready')
    def stop(self):
        if self.proc is not None:
            if self.proc.poll() is None:
                self.proc.terminate()
                try: self.proc.wait(timeout=25)
                except subprocess.TimeoutExpired: self.proc.kill();self.proc.wait(timeout=10)
            self.proc=None
        if self.log: self.log.close();self.log=None
    def cleanup(self):
        errors=[]
        try: self.stop()
        except Exception: errors.append('employee service stop failed')
        # Never touch operational databases; names are constructed from validated suffix.
        for user in reversed(self.users):
            try: self.root_sql(f"DROP USER '{user}'@'localhost';")
            except Exception: errors.append('pilot account cleanup failed: '+user)
        if self.created_db:
            try: self.root_sql('DROP DATABASE `'+safe_db(self.db)+'`;')
            except Exception: errors.append('pilot employee database cleanup failed')
        durable_json(self.out/'pilot-cleanup.json',{'errors':errors})
        if errors: raise RuntimeError('; '.join(errors))
    def request(self,path,body=None,want=200):
        require(self.proc is not None and self.proc.poll() is None,'Pilot service not running')
        if not self.token or time.monotonic()-self.token_time>120:
            r=self.runtime
            self.token=k.token(k.REALM,{'grant_type':'client_credentials','client_id':r['client'],'client_secret':r['secret']})
            c=k.claims(self.token)
            require(k.audiences(c)=={'ai-employee-api'} and c['sub']==r['subject'] and c['azp']==r['client'] and set(c.get('realm_access',{}).get('roles',[]))=={'ai-employee.execute'},'Pilot runtime JWT mismatch')
            self.token_time=time.monotonic()
        result=http(self.base,'POST','/api/v1/employee-runtime'+path,self.token,data=body)
        return expected(result,want,'Pilot runtime '+path)
    def claim(self): return self.request('/claim')
    def lease(self,run):
        require(self.request('/'+run['runCode']+'/check',{'fencingToken':run['fencingToken']})['valid'] is True,'Lease invalid')
    def complete(self,run,status,evidence):
        data=json.loads(json.dumps(evidence,default=str,allow_nan=False))
        require(self.request('/'+run['runCode']+'/complete',{'fencingToken':run['fencingToken'],'status':status,'result':data})['status']==status,'Completion status mismatch')
    def approval_observed(self,run,result):
        data=json.loads(json.dumps(result,default=str,allow_nan=False))
        require(self.request('/'+run['runCode']+'/approval-observed',{'fencingToken':run['fencingToken'],'status':'SUCCEEDED','result':data})['status']=='SUCCEEDED','Approval projection failed')
    def restart(self):
        def stamps():
            raw=self.sql("SELECT TRIGGER_NAME,START_TIME,NEXT_FIRE_TIME FROM QRTZ_TRIGGERS WHERE TRIGGER_GROUP='employee-pilot' ORDER BY TRIGGER_NAME")
            return {row[0]:(int(row[1]),int(row[2])) for row in (line.split('\t') for line in raw.splitlines())}
        before=stamps(); require(len(before)==2,'Missing persistent Quartz triggers')
        self.stop();self.start(); after=stamps()
        require(before.keys()==after.keys() and all(after[n][0]==before[n][0] and after[n][1]>=before[n][1] for n in before),'Quartz schedules were recreated or moved backwards')
        durable_json(self.out/'quartz-restart.json',{'before':before,'after':after})
        check(True,'Java scheduler restart preserves JDBC Quartz trigger identities and original start times')
    def live(self,run,factory):
        from dotenv import load_dotenv
        from rollingstone_common.execution_context import ActorType,create_execution_context,execution_scope,get_context_headers
        from rollingstone_security.oauth2_token_client import OAuth2TokenClient
        from governed_replenishment import live
        load_dotenv(Path(__file__).resolve().parent/'.env')
        secret=os.environ.get('ROLLINGSTONE_AI_CLIENT_SECRET')
        if not secret: raise RuntimeError('Existing Alex client secret missing')
        gid=self.ledger.start(run['correlationId']); success=False
        try:
            guard=LeaseGuard(self.ledger,gid,lambda:self.lease(run))
            ctx=create_execution_context(actor_name='Alex',actor_type=ActorType.AI_EMPLOYEE,application_name='ai-procurement-employee',correlation_id=run['correlationId'])
            with execution_scope(ctx),OAuth2TokenClient(factory,client_id='ai-procurement-employee',client_secret=secret) as client:
                result=asyncio.run(asyncio.wait_for(live(SimpleNamespace(warehouse='DC-ATL',sku='SKU-10003',currency='USD'),factory,client,get_context_headers(),guard),timeout=120))
            result.update(correlationId=run['correlationId'],observedAt=datetime.now(timezone.utc).isoformat(),governanceRunId=gid)
            success=True
        finally:
            state=self.ledger.finish(gid,success)
        require(state=='SUCCEEDED','Governance assessment failed')
        summary=self.ledger.summary(gid); gate=validate_live_report(result,summary)
        durable_json(self.out/(run['runCode']+'-live.json'),{'assessment':result,'governance':summary,'purchaseGate':gate})
        # Keep checkpoint bounded; complete source evidence is on disk.
        short={k:result[k] for k in ('warehouseCode','productSku','conservativeRoundedQty','toolCalls','llmCalls','purchases','flags','correlationId','governanceRunId')}
        return {'assessment':short,'purchaseGate':gate}
    def snapshot(self):
        raw=self.sql("SELECT JSON_OBJECT('runCode',x.run_code,'correlationId',x.correlation_id,'status',x.status,'responsibility',r.responsibility_code,'trigger',x.trigger_type,'attempts',x.attempt_count,'leaseCleared',x.lease_owner IS NULL AND x.lease_expires_at IS NULL,'fencingToken',x.fencing_token,'scheduledFor',CAST(x.scheduled_for AS CHAR),'outbox',(SELECT COUNT(*) FROM employee_outbox o WHERE o.run_id=x.id AND o.status='PUBLISHED'),'checkpoints',(SELECT COUNT(*) FROM execution_checkpoint c WHERE c.run_id=x.id)) FROM execution_run x JOIN employee_responsibility a ON a.id=x.assignment_id JOIN responsibility_definition r ON r.id=a.responsibility_id ORDER BY x.id")
        return [json.loads(line) for line in raw.splitlines() if line]
    def export(self,name):
        durable_json(self.out/name,self.snapshot())


@contextmanager
def isolated_pilot(*args):
    pilot=Pilot(*args)
    try:
        pilot.setup();yield pilot
    finally:
        try:
            pilot.stop()
            if pilot.ready: pilot.export('employee-executions.json')
        finally: pilot.cleanup()


class LostResponse(RuntimeError):
    """Acceptance-only fault injected after a real committed response."""


def run_cases(pilot, proc_sql, factory, call, writer, humans, base, intent_factory, draft_args, amounts, count, refresh_human, soak_hours):
    """Single coordinator, actual Quartz occurrences. Fail closed on any unexpected error."""
    safe_db(proc_sql('SELECT DATABASE()'),PROCUREMENT_DB)
    require(amounts()==(Decimal(3000),Decimal(0),Decimal(0)),'Unexpected starting budget')
    journal_path=pilot.out/'purchase-checkpoints.sqlite3'
    journal=Journal(journal_path)
    scenarios={}; live_runs=[]; restarted=False; pre_restart_codes=set(); post_restart=False
    last_heartbeat=0.0; started=time.monotonic(); first_fence_test=False
    def complete(run,status,evidence):
        pilot.complete(run,status,evidence)
        durable_json(pilot.out/(run['runCode']+'-checkpoint.json'),{'run':run,'status':status,'evidence':evidence})
        print('Completed Quartz occurrence:',run['responsibility'],run['runCode'],status,flush=True)
    def governance(run):
        gid=pilot.ledger.start(run['correlationId']); guard=LeaseGuard(pilot.ledger,gid,lambda:pilot.lease(run))
        return gid,guard
    def settle(gid,success):
        state=pilot.ledger.finish(gid,success); summary=pilot.ledger.summary(gid)
        durable_json(pilot.out/(gid+'-governance.json'),summary)
        require(state==('SUCCEEDED' if success else 'FAILED'),'Governance completion mismatch')
        return summary
    def command(run,guard,name,args,lose=False):
        def remote():
            result=call(writer,name,args,run['correlationId'])
            if lose and name==SUBMIT and result.get('success') is True: raise LostResponse('Simulated lost committed response')
            return result
        return guard.command('procurement:'+name,remote)
    def known_conflict(payload):
        return payload.get('httpStatus')==409 and payload.get('success') is False and payload.get('outcomeUnknown') is not True
    def purchase(run):
        nonlocal journal
        phase=len(scenarios)
        if phase>=3: raise RuntimeError('Unexpected purchasing occurrence after test completion')
        case='ABC'[phase]; qty=(60,80,10)[phase]
        # Actual Quartz run identity, not an invented SQLite due-time occurrence.
        intent=intent_factory('TEST109-'+case,qty,run['runCode'])
        durable_json(pilot.out/(run['runCode']+'-intent.json'),intent)
        gid,guard=governance(run); finished=False
        try:
            if case=='A':
                try: journal.run(intent,lambda n,a:command(run,guard,n,a,lose=True))
                except LostResponse: pass
                else: raise RuntimeError('Expected lost-response fault did not occur')
                summary=settle(gid,False); finished=True
                require(sum(c['state']=='UNCERTAIN' for c in summary['calls'])==1 and count('purchase_order',"status='ISSUED'")==1 and amounts()==(Decimal(2400),Decimal(0),Decimal(600)), 'Lost-response commitment or governance evidence mismatch')
                # Explicit test recovery under the same still-valid lease, with original command payload.
                journal.close();journal=Journal(journal_path)
                previous_gid=gid;gid,guard=governance(run);finished=False
                result=journal.run(intent,lambda n,a:command(run,guard,n,a))
                recovery=settle(gid,True);finished=True
                require(result['authorization']=='AUTONOMOUS_ISSUED' and count('purchase_order')==1 and count('procurement_issuance_outbox')==1 and count('approval_history')==0 and len(recovery['calls'])==1 and recovery['calls'][0]['target']=='procurement:'+SUBMIT,'Recovery created duplicate order or draft')
                check(True,'Quartz purchasing A: autonomous $600 issuance; lost response recovered with original idempotency key and no machine approval')
                scenarios['A']=result
                complete(run,'SUCCEEDED',{'case':'A','intentId':intent['id'],'result':result,'initialGovernanceRun':previous_gid,'recoveryGovernanceRun':gid})
            elif case=='B':
                result=journal.run(intent,lambda n,a:command(run,guard,n,a));settle(gid,True);finished=True
                require(result['status']=='PENDING_APPROVAL' and result['doaDecision']=='HUMAN_APPROVAL' and result['requiredRole']=='procurement.manager.approve' and amounts()==(Decimal(1600),Decimal(800),Decimal(600)),'Expected pending approval with reservation')
                complete(run,'AWAITING_APPROVAL',{'case':'B','intentId':intent['id'],'result':result,'governanceRunId':gid})
                check(True,'Quartz purchasing B: aggregate DOA requires manager quorum; $800 reserved')
                # These are explicitly synthetic test humans. Production approvals are not automated.
                for h in humans[:2]: refresh_human(h)
                ar=result['approvalRequestId']; path='/api/v1/procurement/approvals/'+str(ar)+'/decision'; body={'action':'APPROVE','comment':'Step 116 synthetic acceptance review'}
                partial=expected(http(base,'POST',path,humans[0]['token'],'step116-first-human',body),200,'First human vote')
                require(partial['status']=='PENDING' and count('procurement_issuance_outbox')==1 and amounts()==(Decimal(1600),Decimal(800),Decimal(600)),'Partial quorum unexpectedly issued')
                final=expected(http(base,'POST',path,humans[1]['token'],'step116-final-human',body),200,'Final human vote')
                require(final['status']=='ISSUED' and final['authorization']=='HUMAN_APPROVED_ISSUED' and amounts()==(Decimal(1600),Decimal(0),Decimal(1400)),'Final human approval did not commit')
                require(expected(http(base,'POST',path,humans[1]['token'],'step116-final-human',body),200,'Final vote replay')==final and count('procurement_issuance_outbox')==2,'Final vote replay duplicated issuance')
                pilot.approval_observed(run,final)
                durable_json(pilot.out/(run['runCode']+'-human-approval.json'),{'partial':partial,'final':final})
                check(True,'Distinct test-human votes complete B; approval projected back to original Quartz execution')
                scenarios['B']=final
            else:
                duplicate=command(run,guard,CREATE,draft_args('TEST109-A',60,'step116-duplicate-'+run['runCode']))
                require(known_conflict(duplicate) and count('purchase_order')==2,'Outstanding issued SKU was not blocked')
                calls=[]
                def capture(n,a):
                    response=command(run,guard,n,a);calls.append((n,response));return response
                try: journal.run(intent,capture)
                except RuntimeError:
                    require(len(calls)==2 and calls[0][0]==CREATE and calls[0][1].get('success') is True and calls[1][0]==SUBMIT and known_conflict(calls[1][1]),'Unexpected C failure; requires reconciliation')
                else: raise RuntimeError('Prohibited sourcing unexpectedly accepted')
                number=calls[0][1]['data']['requisitionNumber']
                cancelled=command(run,guard,'cancel_purchase_requisition',{'requisition_number':number,'idempotency_key':'c-'+intent['id']})
                require(cancelled.get('success') is True and amounts()==(Decimal(1600),Decimal(0),Decimal(1400)) and count('purchase_order')==2,'Blocked procurement changed finances')
                summary=settle(gid,False);finished=True
                require(sum(c['state']=='FAILED' for c in summary['calls'])==2,'Expected durable duplicate and risk denials')
                # Disable future synthetic purchases before releasing the current lease.
                pilot.sql("UPDATE execution_schedule SET enabled=FALSE,version=version+1 WHERE schedule_code='ALEX-AUTONOMOUS_PURCHASE'")
                scenarios['C']={'status':'BLOCKED','duplicate':duplicate,'prohibited':calls[1][1],'cancelledDraft':cancelled['data']}
                complete(run,'BLOCKED',{'case':'C','governanceRunId':gid,'result':scenarios['C']})
                check(True,'Quartz purchasing C and cross-cycle duplicate blocked; no new PO, reservation or commitment')
        finally:
            if not finished:
                settle(gid,False)
    def process(run,allow_purchase=True):
        nonlocal first_fence_test,post_restart
        require(run.get('responsibility') in ('LIVE_REPLENISHMENT','AUTONOMOUS_PURCHASE'),'Unrecognized pilot responsibility')
        print('Claimed Quartz occurrence:',run['responsibility'],run['runCode'],flush=True)
        try:
            if not first_fence_test:
                pilot.request('/'+run['runCode']+'/check',{'fencingToken':run['fencingToken']+1},want=409)
                pilot.lease(run);first_fence_test=True
                check(True,'Current lease accepted; stale fencing token rejected')
            if run['responsibility']=='LIVE_REPLENISHMENT':
                evidence=pilot.live(run,factory);complete(run,'SUCCEEDED',evidence)
                live_runs.append(run['runCode'])
                if restarted and run['runCode'] not in pre_restart_codes: post_restart=True
                print('Live assessment:',evidence['purchaseGate']['quantity'],'units; live purchasing gate denied; tool calls:',evidence['assessment']['toolCalls'],flush=True)
            else:
                require(allow_purchase,'Purchasing is disabled during soak')
                purchase(run)
        except BaseException:
            # Never try another purchasing occurrence after an uncertain outcome.
            # Best-effort failure projection; evidence and the journal remain for reconciliation.
            try: pilot.complete(run,'FAILED',{'error':'HANDLER_OR_RECONCILIATION_FAILURE','replay':'MANUAL_ONLY'})
            except Exception: pass
            raise
    def tick(allow_purchase=True):
        nonlocal last_heartbeat
        run=pilot.claim()
        if run: process(run,allow_purchase);return True
        if time.monotonic()-last_heartbeat>=30:
            print('Pilot heartbeat: Quartz service reachable; waiting for next persisted trigger',flush=True);last_heartbeat=time.monotonic()
        time.sleep(3);return False
    try:
        pilot.start()
        check(True,'Independent MySQL-backed Quartz employee service ready; original employee service unchanged')
        check(http(pilot.base,'POST','/api/v1/employee-runtime/claim')[0]==401,'Anonymous Quartz claim denied')
        deadline=time.monotonic()+600
        while len(scenarios)<3 or len(live_runs)<2 or not post_restart:
            require(time.monotonic()<deadline,'Scheduled integration acceptance deadline exceeded')
            tick()
            if not restarted and 'A' in scenarios and live_runs:
                pre_restart_codes={r['runCode'] for r in pilot.snapshot()}
                pilot.restart();restarted=True
        check(post_restart and len(set(live_runs))>=2,'Repeated live four-domain assessments occurred before and after scheduler restart')
        rows=pilot.snapshot(); processed=[r for r in rows if r['runCode'] in set(live_runs) or r['responsibility']=='AUTONOMOUS_PURCHASE' and r['status'] in ('SUCCEEDED','BLOCKED')]
        require(len(processed)==len(live_runs)+3 and all(r['trigger']=='SCHEDULED' and r['attempts']==1 and r['leaseCleared']==1 and r['outbox']==1 and r['checkpoints']>=1 for r in processed),'Persistent execution lifecycle mismatch')
        require(sum(r['checkpoints']==2 for r in processed)==1,'Missing approval observation checkpoint')
        check(True,'All completed business occurrences have Quartz trigger, fenced claim, outbox and persistent checkpoint evidence')
        # Verify emergency suspension across actual scheduler eligibility and the governance gate.
        gid=pilot.ledger.start('step116-suspension-'+pilot.suffix)
        pilot.sql("START TRANSACTION; UPDATE ai_employee SET automation_enabled=FALSE WHERE employee_code='AI-EMP-001'; UPDATE governance_runtime_policy SET enabled=0 WHERE employee_code='AI-EMP-001'; COMMIT;")
        try:
            require(pilot.claim()=={},'Suspended employee claimed an execution')
            try: Guard(pilot.ledger,gid).command(READ_TOOLS[0],lambda:(_ for _ in ()).throw(AssertionError('Suspended call invoked')))
            except Denied as exc: require(str(exc)=='EMPLOYEE_SUSPENDED','Unexpected suspension denial')
            else: raise RuntimeError('Suspended governance admitted a call')
            settle(gid,False)
            check(True,'Emergency suspension blocks both Quartz claims and new governed invocations')
        finally:
            pilot.sql("START TRANSACTION; UPDATE ai_employee SET automation_enabled=TRUE WHERE employee_code='AI-EMP-001'; UPDATE governance_runtime_policy SET enabled=1 WHERE employee_code='AI-EMP-001'; COMMIT;")
        require(count('procurement_issuance_outbox',"authorization_mode='AUTONOMOUS'")==1 and count('procurement_issuance_outbox',"authorization_mode='HUMAN_QUORUM'")==1 and count('approval_history')==2 and count('procurement_doa_evaluation')==2 and count('purchase_order',"status='ISSUED'")==2,'Final issuance/authority/approval evidence mismatch')
        require(count('procurement_issuance_outbox i JOIN procurement_transaction_audit a ON i.correlation_id=a.correlation_id AND BINARY i.actor_subject=a.actor_subject')==2,'Issuance evidence not linked to transaction audit')
        check(True,'Two issued orders, one autonomous and one human-authorized; $1,400 committed, $0 reserved, $1,600 available')
        short_elapsed=time.monotonic()-started
        # A genuine 24-hour soak is optional and measured, not inferred from this short test.
        soak_elapsed=0.0; soak_count=0
        if soak_hours:
            pilot.sql("UPDATE execution_schedule SET interval_seconds=900,version=version+1 WHERE schedule_code='ALEX-LIVE_REPLENISHMENT'")
            soak_start=time.monotonic(); initial=len(live_runs); last_success=soak_start
            print('Starting requested read-only soak:',soak_hours,'hours; purchasing remains disabled',flush=True)
            while time.monotonic()-soak_start<soak_hours*3600:
                if tick(False): last_success=time.monotonic()
                require(time.monotonic()-last_success<1200,'No successful live assessment within soak health window')
            soak_elapsed=time.monotonic()-soak_start; soak_count=len(live_runs)-initial
            require(soak_count>=max(1,int(soak_hours*4)-1),'Insufficient recurring assessments during requested soak')
            check(True,'Requested read-only soak completed with recurring successful assessments')
        require(amounts()==(Decimal(1600),Decimal(0),Decimal(1400)) and count('procurement_issuance_outbox')==2,'Unexpected financial change after purchasing disabled')
        return {'syntheticBudgetInitial':'3000.00','available':'1600.00','reserved':'0.00','committed':'1400.00','issuedPurchaseOrders':2,'autonomousIssued':1,'humanApprovedIssued':1,'liveAssessmentRuns':len(live_runs),'purchaseQuartzRuns':3,'schedulerRestarted':restarted,'shortAcceptanceSeconds':round(short_elapsed,1),'requestedSoakHours':soak_hours,'actualSoakSeconds':round(soak_elapsed,1),'soakAssessmentRuns':soak_count,'livePurchases':0,'externalSupplierTransmissions':0,'llmCalls':0}
    finally: journal.close()
