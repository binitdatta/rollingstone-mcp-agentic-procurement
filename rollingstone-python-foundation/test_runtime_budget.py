import asyncio, concurrent.futures, sqlite3, tempfile, unittest
from pathlib import Path
from contextlib import closing
from rollingstone_governance.runtime_budget import Ledger, Guard, Denied, ceiling, price_usage
ROOT=Path(__file__).resolve().parent.parent

class Rules(unittest.TestCase):
    def test_exact_rates(self): self.assertEqual(price_usage((100,20,30,40),(3000,15000,3750,300)),(190,724500))
    def test_cache_ceiling(self): self.assertEqual(ceiling(100,20,(3000,15000,3750,300)),(120,675000))
    def test_invalid_usage(self):
        for v in (-1,True,1.5):
            with self.assertRaises(ValueError): price_usage((v,0,0,0),(1,1,1,1))
    def test_missing_ceiling(self):
        with self.assertRaises(ValueError): ceiling(0,1,(1,1,1,1))
    def test_overflow(self):
        with self.assertRaises(ValueError): ceiling(10**15,1,(10**15,1,1,1))

class Runtime(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'test.sqlite'
        with closing(self.connect()) as db, db:
            db.executescript((ROOT/'step115-governance/schema.sql').read_text())
            db.execute("INSERT INTO governance_runtime_policy VALUES('AI-EMP-001',1,20,2,2,1000,1000000,1000000,1)")
            db.execute("INSERT INTO governance_runtime_guard VALUES('AI-EMP-001')")
            db.execute("INSERT INTO governance_runtime_tool VALUES('AI-EMP-001','inventory:test',1)")
            db.execute("INSERT INTO governance_runtime_price VALUES('synthetic',1,1,1000,1000,1000,1000)")
        self.ledger=Ledger(self.connect,sqlite=True)
    def tearDown(self): self.tmp.cleanup()
    def connect(self):
        c=sqlite3.connect(self.path,timeout=10); c.row_factory=sqlite3.Row; return c
    def admin(self,s):
        with closing(self.connect()) as c, c: c.execute(s)
    def runid(self): return self.ledger.start('test-correlation')
    def test_tool_success(self):
        run=self.runid(); c=self.ledger.reserve(run,'TOOL','inventory:test'); self.ledger.settle(run,c,'SUCCEEDED'); self.assertEqual(self.ledger.finish(run,True),'SUCCEEDED'); self.assertEqual(len(self.ledger.summary(run)['calls']),1)
    def test_unknown_tool(self):
        with self.assertRaisesRegex(Denied,'TOOL_NOT_ALLOWED'): self.ledger.reserve(self.runid(),'TOOL','procurement:write')
    def test_tool_cap(self):
        run=self.runid()
        for _ in range(2): self.ledger.reserve(run,'TOOL','inventory:test')
        with self.assertRaisesRegex(Denied,'TOOL_CALL_LIMIT'): self.ledger.reserve(run,'TOOL','inventory:test')
    def test_daily_runs(self):
        self.admin('UPDATE governance_runtime_policy SET max_daily_runs=1'); self.runid()
        with self.assertRaisesRegex(Denied,'DAILY_RUN_LIMIT'): self.runid()
    def test_suspend_before_start(self):
        self.admin('UPDATE governance_runtime_policy SET enabled=0')
        with self.assertRaisesRegex(Denied,'EMPLOYEE_SUSPENDED'): self.runid()
    def test_suspend_during_run(self):
        r=self.runid(); self.admin('UPDATE governance_runtime_policy SET enabled=0')
        with self.assertRaisesRegex(Denied,'EMPLOYEE_SUSPENDED'): self.ledger.reserve(r,'TOOL','inventory:test')
        self.assertEqual(self.ledger.finish(r,False),'FAILED')
    def test_finish_twice_denied(self):
        r=self.runid(); self.ledger.finish(r,True)
        with self.assertRaisesRegex(Denied,'RUN_NOT_ACTIVE'): self.ledger.finish(r,True)
    def test_missing_price(self):
        with self.assertRaisesRegex(Denied,'MODEL_PRICE_MISSING'): self.ledger.reserve(self.runid(),'LLM','unknown',input_ceiling=1,output_ceiling=1)
    def test_zero_llm_cap(self):
        self.admin('UPDATE governance_runtime_policy SET max_llm_calls=0')
        with self.assertRaisesRegex(Denied,'LLM_CALL_LIMIT'): self.ledger.reserve(self.runid(),'LLM','synthetic',input_ceiling=1,output_ceiling=1)
    def test_token_limit(self):
        with self.assertRaisesRegex(Denied,'TOKEN_LIMIT'): self.ledger.reserve(self.runid(),'LLM','synthetic',input_ceiling=1000,output_ceiling=1)
    def test_run_cost_limit(self):
        self.admin('UPDATE governance_runtime_policy SET max_run_nano_usd=100')
        with self.assertRaisesRegex(Denied,'RUN_COST_LIMIT'): self.ledger.reserve(self.runid(),'LLM','synthetic',input_ceiling=1,output_ceiling=1)
    def test_concurrent_daily_cost(self):
        a,b=self.runid(),self.runid()
        def attempt(r):
            try: return self.ledger.reserve(r,'LLM','synthetic',input_ceiling=400,output_ceiling=200)
            except Denied as e: return str(e)
        with concurrent.futures.ThreadPoolExecutor(2) as pool: results=list(pool.map(attempt,(a,b)))
        self.assertEqual(results.count('DAILY_COST_LIMIT'),1)
    def test_actual_cost_and_price_snapshot(self):
        r=self.runid(); c=self.ledger.reserve(r,'LLM','synthetic',input_ceiling=100,output_ceiling=50); self.admin('UPDATE governance_runtime_price SET input_rate=2000,price_version=2'); self.ledger.settle(r,c,'SUCCEEDED',(50,20,0,0)); item=self.ledger.summary(r)['calls'][0]; self.assertEqual(item['actual_cost'],70000); self.assertEqual(item['price_version'],1)
    def test_unknown_usage_keeps_hold(self):
        r=self.runid(); c=self.ledger.reserve(r,'LLM','synthetic',input_ceiling=100,output_ceiling=100); self.assertEqual(self.ledger.settle(r,c,'FAILED'),'UNCERTAIN'); self.assertIsNone(self.ledger.summary(r)['calls'][0]['actual_cost'])
        with self.assertRaisesRegex(Denied,'MODEL_USAGE_RECONCILIATION_REQUIRED'): self.ledger.reserve(self.runid(),'LLM','synthetic',input_ceiling=1,output_ceiling=1)
    def test_overrun_records_actual(self):
        r=self.runid(); c=self.ledger.reserve(r,'LLM','synthetic',input_ceiling=10,output_ceiling=10); self.assertEqual(self.ledger.settle(r,c,'SUCCEEDED',(11,10,0,0)),'OVERRUN'); self.assertEqual(self.ledger.summary(r)['calls'][0]['actual_cost'],21000); self.assertEqual(self.ledger.finish(r,True),'FAILED')
    def test_denial_is_durable(self):
        with self.assertRaises(Denied): self.ledger.reserve(self.runid(),'TOOL','other')
        with closing(self.connect()) as c, c: self.assertEqual(c.execute("SELECT reason FROM governance_runtime_event WHERE event_type='DENIED'").fetchone()[0],'TOOL_NOT_ALLOWED')
    def test_denied_callback_not_invoked(self):
        called=[]; g=Guard(self.ledger,self.runid())
        with self.assertRaises(Denied): g.command('other',lambda:called.append(1))
        self.assertEqual(called,[])
    def test_guard_async(self):
        r=self.runid(); g=Guard(self.ledger,r); self.assertEqual(asyncio.run(g.tool('inventory:test',lambda:asyncio.sleep(0,result=42))),42); self.assertEqual(self.ledger.finish(r,True),'SUCCEEDED')
    def test_command_rejection(self):
        r=self.runid(); g=Guard(self.ledger,r); self.assertEqual(g.command('inventory:test',lambda:{'success':False}),{'success':False}); self.assertEqual(self.ledger.finish(r,True),'FAILED')
    def test_command_uncertain(self):
        r=self.runid(); g=Guard(self.ledger,r); g.command('inventory:test',lambda:{'success':False,'outcomeUnknown':True}); self.assertEqual(self.ledger.summary(r)['calls'][0]['state'],'UNCERTAIN')
    def test_invalid_usage_retains_hold(self):
        r=self.runid(); g=Guard(self.ledger,r)
        with self.assertRaises(ValueError): g.model('synthetic',lambda:None,input_ceiling=10,output_ceiling=10,usage_of=lambda x:(-1,0,0,0))
        self.assertEqual(self.ledger.summary(r)['calls'][0]['state'],'UNCERTAIN')
    def test_model_guard(self):
        r=self.runid(); g=Guard(self.ledger,r); self.assertEqual(g.model('synthetic',lambda:'response',input_ceiling=10,output_ceiling=10,usage_of=lambda x:(5,5,0,0)),'response'); self.assertEqual(self.ledger.finish(r,True),'SUCCEEDED')
    def test_model_failure_holds(self):
        r=self.runid(); g=Guard(self.ledger,r)
        def broken(): raise TimeoutError('lost response')
        with self.assertRaises(TimeoutError): g.model('synthetic',broken,input_ceiling=10,output_ceiling=10,usage_of=lambda x:None)
        self.assertEqual(self.ledger.summary(r)['calls'][0]['state'],'UNCERTAIN')
    def test_missing_policy_guard(self):
        self.admin('DELETE FROM governance_runtime_guard')
        with self.assertRaisesRegex(Denied,'MISSING_POLICY_GUARD'): self.runid()
    def test_no_double_settlement(self):
        r=self.runid(); c=self.ledger.reserve(r,'TOOL','inventory:test'); self.ledger.settle(r,c,'SUCCEEDED')
        with self.assertRaisesRegex(Denied,'CALL_NOT_RESERVED'): self.ledger.settle(r,c,'SUCCEEDED')
    def test_unfinished_call_not_success(self):
        r=self.runid(); self.ledger.reserve(r,'TOOL','inventory:test'); self.assertEqual(self.ledger.finish(r,True),'FAILED')

if __name__=='__main__': unittest.main()
