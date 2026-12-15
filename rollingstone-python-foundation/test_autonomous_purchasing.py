import copy
import tempfile
import unittest
from pathlib import Path
from datetime import datetime,timezone,timedelta
from unittest.mock import Mock
from alex_purchase_workflow import Journal,plan,CREATE,SUBMIT
import test_procurement_write_tools as bridge_tests
from rollingstone_mcp.procurement_write_tools import execute

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'journal.sqlite';self.journal=Journal(self.path)
        day=datetime.now(timezone.utc).date()
        self.report={'warehouseCode':'DC','productSku':'SKU','uom':'EA','asOf':day.isoformat(),'authorization':'NOT_AUTHORIZED','flags':[],'budgetStatus':'ESTIMATED_SUFFICIENT','conservativeRoundedQty':60,'planningLeadDays':7}
        self.offer={'warehouseCode':'DC','productSku':'SKU','uom':'EA','offerCode':'OFFER'}
        self.intent=plan(self.report,self.offer,'occurrence-1');self.calls=[];self.remote={};self.number='PR-'+'a'*32
    def tearDown(self): self.journal.close();self.tmp.cleanup()
    def call(self,name,args):
        self.calls.append((name,copy.deepcopy(args))); key=args['idempotency_key']
        if key not in self.remote:
            self.remote[key]={'success':True,'data':{'requisitionNumber':self.number,'status':'DRAFT' if name==CREATE else 'ISSUED','authorization':'NOT_AUTHORIZED' if name==CREATE else 'AUTONOMOUS_ISSUED'}}
        return self.remote[key]
    def test_plan_keys_stable(self):
        self.assertEqual(self.intent,plan(self.report,self.offer,'occurrence-1'));self.assertNotEqual(self.intent['id'],plan(self.report,self.offer,'occurrence-2')['id'])
    def test_flag_blocks(self):
        self.report['flags']=['OVERDUE_PO'];self.assertRaises(ValueError,plan,self.report,self.offer,'x')
    def test_budget_blocks(self):
        self.report['budgetStatus']='UNKNOWN';self.assertRaises(ValueError,plan,self.report,self.offer,'x')
    def test_wrong_offer_blocks(self):
        self.offer['productSku']='OTHER';self.assertRaises(ValueError,plan,self.report,self.offer,'x')
    def test_stale_report_blocks(self):
        self.report['asOf']=(datetime.now(timezone.utc).date()-timedelta(days=1)).isoformat();self.assertRaises(ValueError,plan,self.report,self.offer,'x')
    def test_no_need_blocks(self):
        self.report['conservativeRoundedQty']=0;self.assertRaises(ValueError,plan,self.report,self.offer,'x')
    def test_boolean_qty_blocks(self):
        self.report['conservativeRoundedQty']=True;self.assertRaises(ValueError,plan,self.report,self.offer,'x')
    def test_due_scheduler(self):
        self.journal.schedule(self.intent,100);self.assertIsNone(self.journal.run_due(99,self.call));self.assertEqual(self.calls,[])
        self.journal.close();self.journal=Journal(self.path);self.assertEqual(self.journal.run_due(100,self.call)['status'],'ISSUED');self.assertIsNone(self.journal.run_due(101,self.call));self.assertEqual(len(self.calls),2)
    def test_draft_response_lost(self):
        def fail(name,args): self.call(name,args);raise TimeoutError()
        self.journal.schedule(self.intent,100);self.assertRaises(TimeoutError,self.journal.run_due,100,fail);self.assertIsNone(self.journal.run_due(101,self.call));self.journal.close();self.journal=Journal(self.path)
        self.assertEqual(self.journal.resume(self.intent['id'],self.call)['status'],'ISSUED');self.assertEqual(self.calls[0],self.calls[1]);self.assertEqual(len(self.remote),2)
    def test_submit_response_lost(self):
        def fail(name,args):
            r=self.call(name,args)
            if name==SUBMIT: raise TimeoutError()
            return r
        self.journal.schedule(self.intent,100);self.assertRaises(TimeoutError,self.journal.run_due,100,fail);self.journal.close();self.journal=Journal(self.path)
        self.assertEqual(self.journal.resume(self.intent['id'],self.call)['status'],'ISSUED');self.assertEqual(self.calls[1],self.calls[2]);self.assertEqual(len(self.remote),2)
        self.journal.resume(self.intent['id'],self.call);self.assertEqual(len(self.calls),3)
    def test_stale_queued_assessment_denied(self):
        stale=copy.deepcopy(self.intent);stale['assessment']['asOf']=(datetime.now(timezone.utc).date()-timedelta(days=1)).isoformat()
        self.journal.schedule(stale,100);self.assertRaises(RuntimeError,self.journal.run_due,100,self.call);self.assertEqual(self.calls,[])
    def test_changed_payload_denied(self):
        self.journal.schedule(self.intent,100);changed=copy.deepcopy(self.intent);changed['draft']['quantity']=70;self.assertRaises(ValueError,self.journal.schedule,changed,100)
    def test_known_conflict_not_retried_automatically(self):
        self.journal.schedule(self.intent,100);self.assertRaises(RuntimeError,self.journal.run_due,100,lambda n,a:{'success':False,'errorCode':'CONFLICT'});self.assertIsNone(self.journal.run_due(101,self.call));self.assertEqual(self.calls,[])
    def test_pending_human(self):
        def pending(name,args):
            result=self.call(name,args)
            if name==SUBMIT: result['data'].update(status='PENDING_APPROVAL',authorization='NOT_AUTHORIZED')
            return result
        self.journal.schedule(self.intent,100);self.assertEqual(self.journal.run_due(100,pending)['status'],'PENDING_APPROVAL');self.assertIsNone(self.journal.run_due(101,self.call))

class IssuanceBridgeTests(unittest.TestCase):
    def setUp(self):
        self.base=bridge_tests.BridgeTests();self.base.setUp();self.base.result['data'].update(status='ISSUED',authorization='AUTONOMOUS_ISSUED',doaDecision='AUTONOMOUS_ELIGIBLE',poNumber='PO-'+'b'*32)
    def call(self,enabled=True,op='submit'):
        b=self.base
        return execute(op,{'requisition_number':b.number,'idempotency_key':'submit-1'},principal=b.principal,token='incoming',exchanger=b.exchanger,client=b.client,api='http://127.0.0.1:19999/api/v1',headers=b.headers,downstream_validator=b.validator,issuance_enabled=enabled)
    def test_enabled_accepts_issued(self): self.assertTrue(self.call()['success'])
    def test_disabled_rejects_issued(self): self.assertTrue(self.call(False)['outcomeUnknown'])
    def test_no_authority_rejects(self): self.base.result['data']['doaDecision']='HUMAN_APPROVAL';self.assertTrue(self.call()['outcomeUnknown'])
    def test_invalid_po_rejects(self): self.base.result['data']['poNumber']='invalid';self.assertTrue(self.call()['outcomeUnknown'])
    def test_wrong_operation_rejects(self): self.assertTrue(self.call(op='cancel')['outcomeUnknown'])
    def test_human_authorization_not_accepted_as_autonomous(self): self.base.result['data']['authorization']='HUMAN_APPROVED_ISSUED';self.assertTrue(self.call()['outcomeUnknown'])

if __name__=='__main__':unittest.main()
