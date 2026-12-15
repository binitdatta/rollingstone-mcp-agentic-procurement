import asyncio
import contextlib
import copy
import io
import json
import sqlite3
import tempfile
import unittest
import zipfile
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

import integrated_pilot as p
from alex_purchase_workflow import plan, CREATE, SUBMIT
from governed_observer import execute_claim, TOOL
from rollingstone_governance.runtime_budget import Ledger, Denied


def tiers():
    return [dict(tier_rank=i+1,decision=d,max_quantity=q,max_order_value=a,required_approver_role=r) for i,(d,q,a,r) in enumerate((('AUTONOMOUS',100,'2500.00',None),('HUMAN_APPROVAL',500,'10000.00','procurement.manager'),('HUMAN_APPROVAL',2000,'50000.00','procurement.director'),('BLOCK',None,None,None)))]


class Rules(unittest.TestCase):
    def setUp(self):self.policy=dict(status='ACTIVE',currency='USD',quantity_uom='EA',policy_version=1);self.tiers=tiers()
    def project(self):return p.policy_projection(self.policy,self.tiers,'verified-subject')
    def test_policy_projection(self):self.assertEqual(self.project()['quantities'],[100,500,2000]);self.assertFalse(self.project()['executive'])
    def test_inactive(self):self.policy['status']='DRAFT';self.assertRaises(ValueError,self.project)
    def test_currency(self):self.policy['currency']='EUR';self.assertRaises(ValueError,self.project)
    def test_wrong_role(self):self.tiers[1]['required_approver_role']='invented';self.assertRaises(ValueError,self.project)
    def test_nonmonotonic(self):self.tiers[1]['max_quantity']=100;self.assertRaises(ValueError,self.project)
    def test_fractional_quantity(self):self.tiers[0]['max_quantity']='100.5';self.assertRaises(ValueError,self.project)
    def test_executive_not_assumed(self):self.tiers[3]['decision']='HUMAN_APPROVAL';self.assertRaises(ValueError,self.project)
    def test_live_db_denied(self):self.assertRaises(ValueError,p.safe_db,'ai_employee_db');self.assertRaises(ValueError,p.safe_db,'procurement_db',p.PROCUREMENT_DB)
    def test_db_suffix(self):self.assertEqual(p.safe_db('employee_step116_test_0123456789'),'employee_step116_test_0123456789');self.assertRaises(ValueError,p.safe_db,'employee_step116_test_0123456789;')
    def test_soak_args(self):self.assertEqual(p.parse_args(['--soak-hours','24']).soak_hours,24);self.assertEqual(p.parse_args([]).soak_hours,0)
    def test_invalid_soak(self):
        with contextlib.redirect_stderr(io.StringIO()):
            for x in ('nan','25','-1','.1'):
                with self.assertRaises(SystemExit):p.parse_args(['--soak-hours',x])
    def make_jar(self,path,extra=''):
        nested=io.BytesIO()
        names=['JOB_DETAILS','TRIGGERS','SIMPLE_TRIGGERS','CRON_TRIGGERS','SIMPROP_TRIGGERS','BLOB_TRIGGERS','CALENDARS','PAUSED_TRIGGER_GRPS','FIRED_TRIGGERS','SCHEDULER_STATE','LOCKS']
        with zipfile.ZipFile(nested,'w') as z:z.writestr('org/quartz/impl/jdbcjobstore/tables_mysql_innodb.sql','\n'.join('DROP TABLE IF EXISTS QRTZ_'+n+';\nCREATE TABLE QRTZ_'+n+' (id INT);' for n in names)+extra)
        with zipfile.ZipFile(path,'w') as z:z.writestr('BOOT-INF/lib/quartz-2.5.2.jar',nested.getvalue())
    def test_quartz_ddl_no_drop(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'employee.jar';self.make_jar(path);ddl,tables=p.quartz_ddl(path);self.assertNotIn('DROP TABLE',ddl);self.assertEqual(len(tables),11)
    def test_quartz_ddl_reject_use(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'employee.jar';self.make_jar(path,'\nUSE ai_employee_db;');self.assertRaises(RuntimeError,p.quartz_ddl,path)
    def test_evidence_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'report.json';p.durable_json(path,{'ok':True});self.assertRaises(FileExistsError,p.durable_json,path,{'ok':False});self.assertTrue(json.loads(path.read_text())['ok'])
    def live(self):
        return dict(authorization='NOT_AUTHORIZED',purchases=0,llmCalls=0,warehouseCode='DC-ATL',productSku='SKU-10003',correlationId='test',toolCalls=1,conservativeRoundedQty=356,flags=['OVERDUE_PO']),dict(state='SUCCEEDED',correlation_id='test',calls=[dict(kind='TOOL',target=p.READ_TOOLS[0],state='SUCCEEDED',actual_cost=0)])
    def test_live_gate(self):r,s=self.live();self.assertEqual(p.validate_live_report(r,s)['status'],'NOT_AUTHORIZED')
    def test_live_wrong_correlation(self):r,s=self.live();s['correlation_id']='other';self.assertRaises(RuntimeError,p.validate_live_report,r,s)
    def test_live_unlisted_tool(self):r,s=self.live();s['calls'][0]['target']=p.WRITE_TOOLS[0];self.assertRaises(RuntimeError,p.validate_live_report,r,s)
    def test_live_paid_cost_denied(self):r,s=self.live();s['calls'][0]['actual_cost']=1;self.assertRaises(RuntimeError,p.validate_live_report,r,s)


class LedgerCase(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.out=Path(self.tmp.name);self.db=self.out/'ledger.sqlite'
        with contextlib.closing(self.connect()) as db,db:
            db.executescript((p.ROOT/'step115-governance/schema.sql').read_text());db.execute("INSERT INTO governance_runtime_policy VALUES('AI-EMP-001',1,200,20,0,0,0,0,1)");db.execute("INSERT INTO governance_runtime_guard VALUES('AI-EMP-001')")
            db.executemany("INSERT INTO governance_runtime_tool VALUES('AI-EMP-001',?,1)",[(t,) for t in (*p.READ_TOOLS,*p.WRITE_TOOLS)])
        self.ledger=Ledger(self.connect,sqlite=True)
    def tearDown(self):self.tmp.cleanup()
    def connect(self):db=sqlite3.connect(self.db,timeout=10);db.row_factory=sqlite3.Row;return db
    def enabled(self,value):
        with contextlib.closing(self.connect()) as db,db:db.execute('UPDATE governance_runtime_policy SET enabled=?',(value,))
    def test_lease_before_command(self):
        run=self.ledger.start('lease-test');cb=Mock();lease=Mock(side_effect=RuntimeError('expired'))
        with self.assertRaises(RuntimeError):p.LeaseGuard(self.ledger,run,lease).command(p.WRITE_TOOLS[0],cb)
        cb.assert_not_called();self.assertEqual(self.ledger.summary(run)['calls'],[])
    def test_lease_after_reserve(self):
        run=self.ledger.start('lease-test');cb=Mock();lease=Mock(side_effect=[None,RuntimeError('expired')])
        with self.assertRaises(RuntimeError):p.LeaseGuard(self.ledger,run,lease).command(p.WRITE_TOOLS[0],cb)
        cb.assert_not_called();self.assertEqual(self.ledger.summary(run)['calls'][0]['state'],'UNCERTAIN')
    def claim(self):return dict(responsibility='SHORTAGE_MONITOR',runCode=str(uuid4()),correlationId='observer-test',fencingToken=1,leaseSeconds=120)
    async def observe(self):return dict(tool='get_replenishment_candidates',toolCalls=1,llmCalls=0,llmCostUsd=0,items=[{'sku':'X'}],totalElements=1)
    def complete(self,run,success,evidence):return {'status':'SUCCEEDED' if success else 'FAILED'}
    def test_operational_observer(self):
        r,e=execute_claim(self.claim(),self.ledger,self.observe,self.complete);self.assertEqual(r['status'],'SUCCEEDED');self.assertEqual(self.ledger.summary(e['governanceRunId'])['calls'][0]['target'],TOOL)
    def test_observer_suspended(self):
        self.enabled(0);cb=Mock();r,e=execute_claim(self.claim(),self.ledger,cb,self.complete);cb.assert_not_called();self.assertEqual(r['status'],'FAILED')
    def test_observer_rejects_purchase_claim(self):
        claim=self.claim();claim['responsibility']='AUTONOMOUS_PURCHASE';cb=Mock();self.assertRaises(ValueError,execute_claim,claim,self.ledger,cb,self.complete);cb.assert_not_called()
    def test_observer_tool_failure(self):
        async def failed():raise TimeoutError()
        r,e=execute_claim(self.claim(),self.ledger,failed,self.complete);self.assertEqual(r['status'],'FAILED');self.assertEqual(self.ledger.summary(e['governanceRunId'])['calls'][0]['state'],'UNCERTAIN')
    def test_observer_result_invalid(self):
        async def invalid():return {'tool':'unexpected'}
        r,e=execute_claim(self.claim(),self.ledger,invalid,self.complete);self.assertEqual(r['status'],'FAILED');self.assertEqual(self.ledger.summary(e['governanceRunId'])['state'],'FAILED')
    def test_observer_mismatch_completion(self):
        self.assertRaises(RuntimeError,execute_claim,self.claim(),self.ledger,self.observe,lambda *_:{'status':'FAILED'})
    def test_complete_integrated_coordinator(self):
        # Exercise the real Step 113 journal and Step 115 ledger; external services simulated.
        # This does not claim live Java/Quartz or Keycloak verification.
        outer=self
        class FakePilot:
            def __init__(self):
                self.out=outer.out;self.ledger=outer.ledger;self.suffix='0123456789';self.base='http://127.0.0.1:1';self.rows=[];self.disabled=False
                self.queue=['AUTONOMOUS_PURCHASE','LIVE_REPLENISHMENT','AUTONOMOUS_PURCHASE','LIVE_REPLENISHMENT','AUTONOMOUS_PURCHASE']
            def start(self):pass
            def restart(self):pass
            def snapshot(self):return copy.deepcopy(self.rows)
            def claim(self):
                if self.disabled or not self.queue:return {}
                code=str(uuid4());r={'runCode':code,'correlationId':'alex-scheduled-'+code,'responsibility':self.queue.pop(0),'fencingToken':1,'leaseSeconds':240};self.rows.append({**r,'status':'RUNNING','trigger':'SCHEDULED','attempts':1,'leaseCleared':0,'outbox':1,'checkpoints':0});return r
            def lease(self,run):pass
            def request(self,*a,**kw):return {}
            def complete(self,run,status,evidence):
                row=next(r for r in self.rows if r['runCode']==run['runCode']);row.update(status=status,leaseCleared=1,checkpoints=1)
            def approval_observed(self,run,result):
                row=next(r for r in self.rows if r['runCode']==run['runCode']);row.update(status='SUCCEEDED',checkpoints=2)
            def live(self,run,factory):
                gid=self.ledger.start(run['correlationId']);g=p.Guard(self.ledger,gid);asyncio.run(g.tool(p.READ_TOOLS[0],lambda:asyncio.sleep(0,result=True)));self.ledger.finish(gid,True)
                return {'assessment':{'toolCalls':1},'purchaseGate':{'quantity':356,'status':'NOT_AUTHORIZED'}}
            def sql(self,s):
                if 'governance_runtime_policy SET enabled=0' in s:self.disabled=True;outer.enabled(0)
                elif 'governance_runtime_policy SET enabled=1' in s:self.disabled=False;outer.enabled(1)
        pilot=FakePilot();orders={};drafts={};cache={};votes=[]
        def amounts():
            reserved=sum(o['amount'] for o in orders.values() if o['status']=='PENDING_APPROVAL');committed=sum(o['amount'] for o in orders.values() if o['status']=='ISSUED');return tuple(Decimal(x) for x in (3000-reserved-committed,reserved,committed))
        def count(table,where='1=1'):
            if table=='approval_history':return len(votes)
            if table=='purchase_order':return sum(1 for x in orders.values() if where=='1=1' or x['status']=='ISSUED')
            if table=='procurement_doa_evaluation':return len(orders)
            if table.startswith('procurement_issuance_outbox'):
                issued=[x for x in orders.values() if x['status']=='ISSUED'];return sum(1 for x in issued if where=='1=1' or x['mode'] in where)
            raise AssertionError(table)
        def conflict():return dict(success=False,httpStatus=409,outcomeUnknown=False,errorCode='CONFLICT')
        def call(actor,n,a,correlation):
            key=a['idempotency_key']
            if key in cache:return cache[key]
            if n==CREATE:
                offer=a['offer_code']
                if offer in orders:return conflict()
                number='PR-'+uuid4().hex;drafts[number]=offer;data=dict(requisitionNumber=number,status='DRAFT',authorization='NOT_AUTHORIZED')
            elif n==SUBMIT:
                number=a['requisition_number'];offer=drafts[number]
                if offer.endswith('C'):return conflict()
                autonomous=offer.endswith('A');po='PO-'+uuid4().hex
                orders[offer]=dict(status='ISSUED' if autonomous else 'PENDING_APPROVAL',amount=600 if autonomous else 800,mode='AUTONOMOUS' if autonomous else 'HUMAN_QUORUM',po=po)
                data=dict(requisitionNumber=number,poNumber=po,status=orders[offer]['status'],authorization='AUTONOMOUS_ISSUED' if autonomous else 'NOT_AUTHORIZED',doaDecision='AUTONOMOUS_ELIGIBLE' if autonomous else 'HUMAN_APPROVAL',requiredRole='procurement.manager.approve',approvalRequestId=1)
            else:data=dict(requisitionNumber=a['requisition_number'],status='CANCELLED',authorization='NOT_AUTHORIZED')
            cache[key]=dict(success=True,httpStatus=200,data=data);return cache[key]
        def http(base,method,path,token=None,key=None,data=None):
            if path.endswith('/claim'):return 401,{}
            if key in votes:return 200,{'data':{'status':'ISSUED','authorization':'HUMAN_APPROVED_ISSUED'}}
            votes.append(key)
            if len(votes)==1:return 200,{'data':{'status':'PENDING'}}
            orders['TEST109-B']['status']='ISSUED';return 200,{'data':{'status':'ISSUED','authorization':'HUMAN_APPROVED_ISSUED'}}
        def intent(offer,q,occurrence):
            common={'warehouseCode':'TEST109-DC','productSku':'TEST109-SKU-'+offer[-1],'uom':'EA'}
            r={**common,'authorization':'NOT_AUTHORIZED','flags':[],'budgetStatus':'ESTIMATED_SUFFICIENT','conservativeRoundedQty':q,'planningLeadDays':7,'asOf':datetime.now(timezone.utc).date().isoformat()}
            return plan(r,{**common,'offerCode':offer},occurrence)
        with patch.object(p,'http',http),contextlib.redirect_stdout(io.StringIO()):
            result=p.run_cases(pilot,lambda _: 'procurement_step113_test_0123456789',None,call,{},[{'token':'h1'},{'token':'h2'}],'http://127.0.0.1:1',intent,lambda offer,q,key:{'offer_code':offer,'quantity':q,'idempotency_key':key},amounts,count,lambda h:None,0)
        self.assertEqual(result['issuedPurchaseOrders'],2);self.assertEqual(result['committed'],'1400.00');self.assertEqual(result['liveAssessmentRuns'],2);self.assertEqual(result['actualSoakSeconds'],0)

if __name__=='__main__':unittest.main()
