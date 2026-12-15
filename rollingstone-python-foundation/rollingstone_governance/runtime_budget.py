"""Durable admission ledger. Costs are integer nano-USD, rates nano-USD/token.
MySQL is the deployed backend; SQLite is only the single-process test dialect.
Every admission serializes on the employee policy row. No network call inside a DB transaction.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4
import re

MAX = 10**15
class Denied(RuntimeError): pass

def integer(value, name):
    if type(value) is not int or not 0 <= value <= MAX:
        raise ValueError('Invalid '+name)
    return value

def identifier(value, length=150):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_.:/-]{1,%d}' % length,value):
        raise ValueError('Invalid identifier')
    return value

def price_usage(usage, rates):
    if len(usage)!=4 or len(rates)!=4: raise ValueError('Expected four usage and rate components')
    u=[integer(x,'token usage') for x in usage]; r=[integer(x,'rate') for x in rates]
    return integer(sum(u),'total tokens'),integer(sum(a*b for a,b in zip(u,r)),'total cost')

def ceiling(input_tokens, output_tokens, rates):
    i=integer(input_tokens,'input ceiling'); o=integer(output_tokens,'output ceiling')
    if i<1 or o<1 or len(rates)!=4: raise ValueError('Invalid model ceiling')
    r=[integer(x,'rate') for x in rates]
    return integer(i+o,'token ceiling'),integer(i*max(r[0],r[2],r[3])+o*r[1],'cost ceiling')

class Ledger:
    def __init__(self, connect, employee='AI-EMP-001', *, sqlite=False):
        self.connect=connect; self.employee=identifier(employee,40); self.sqlite=sqlite
    @contextmanager
    def _tx(self):
        db=self.connect(); cur=None
        try:
            if self.sqlite:
                db.execute('PRAGMA foreign_keys=ON'); db.execute('BEGIN IMMEDIATE'); cur=db.cursor()
            else:
                db.start_transaction(isolation_level='READ COMMITTED'); cur=db.cursor(dictionary=True)
            yield cur
            db.commit()
        except Denied:
            # Denials are emitted before any other mutation. Persist the denial evidence.
            db.commit(); raise
        except BaseException:
            db.rollback(); raise
        finally:
            if cur is not None: cur.close()
            db.close()
    def _q(self,c,sql,args=()):
        c.execute(sql if self.sqlite else sql.replace('?', '%s'),args)
        return c
    def _one(self,c,sql,args=()):
        cur=self._q(c,sql,args); row=cur.fetchone()
        if row is None: return None
        return dict(row) if not isinstance(row,dict) else row
    def _now(self,c):
        if self.sqlite: return datetime.now(timezone.utc).isoformat(timespec='microseconds')
        row=self._one(c,"SELECT DATE_FORMAT(UTC_TIMESTAMP(6),'%Y-%m-%dT%H:%i:%s.%fZ') AS stamp")
        return row['stamp']
    def _event(self,c,kind,reason,run=None,call=None):
        stamp=self._now(c)
        self._q(c,'INSERT INTO governance_runtime_event VALUES(?,?,?,?,?,?,?,?)',(uuid4().hex,self.employee,run,call,kind,reason,stamp[:10],stamp))
    def _deny(self,c,reason,run=None):
        self._event(c,'DENIED',reason,run); raise Denied(reason)
    def _policy(self,c):
        guard=self._one(c,'SELECT employee_code FROM governance_runtime_guard WHERE employee_code=?'+('' if self.sqlite else ' FOR UPDATE'),(self.employee,))
        if guard is None: self._deny(c,'MISSING_POLICY_GUARD')
        p=self._one(c,'SELECT * FROM governance_runtime_policy WHERE employee_code=?'+('' if self.sqlite else ' FOR SHARE'),(self.employee,))
        if p is None: self._deny(c,'MISSING_POLICY')
        return p
    def _run(self,c,run):
        row=self._one(c,'SELECT * FROM governance_runtime_run WHERE run_id=? AND employee_code=?',(run,self.employee))
        if row is None or row['state']!='RUNNING': self._deny(c,'RUN_NOT_ACTIVE',run)
        return row
    def start(self,correlation):
        identifier(correlation,100); run=uuid4().hex
        with self._tx() as c:
            p=self._policy(c); day=self._now(c)[:10]
            if not p['enabled']: self._deny(c,'EMPLOYEE_SUSPENDED')
            n=self._one(c,'SELECT COUNT(*) AS n FROM governance_runtime_run WHERE employee_code=? AND started_day=?',(self.employee,day))['n']
            if n>=p['max_daily_runs']: self._deny(c,'DAILY_RUN_LIMIT')
            self._q(c,'INSERT INTO governance_runtime_run VALUES(?,?,?,?,?,?)',(run,self.employee,correlation,day,'RUNNING',p['policy_version']))
            self._event(c,'RUN_STARTED','ADMITTED',run)
        return run
    def reserve(self,run,kind,target,*,input_ceiling=0,output_ceiling=0):
        identifier(run,64); identifier(target); call=uuid4().hex
        if kind not in ('TOOL','LLM'): raise ValueError('Unknown call kind')
        with self._tx() as c:
            p=self._policy(c); self._run(c,run); day=self._now(c)[:10]
            if not p['enabled']: self._deny(c,'EMPLOYEE_SUSPENDED',run)
            totals=self._one(c,"""SELECT COALESCE(SUM(CASE WHEN kind='TOOL' THEN 1 ELSE 0 END),0) AS tools,
              COALESCE(SUM(CASE WHEN kind='LLM' THEN 1 ELSE 0 END),0) AS llms,
              COALESCE(SUM(COALESCE(actual_tokens,reserved_tokens)),0) AS tokens,
              COALESCE(SUM(COALESCE(actual_cost,reserved_cost)),0) AS cost FROM governance_runtime_call WHERE run_id=?""",(run,))
            tokens=cost=0; rates=(None,)*4; version=None
            if kind=='TOOL':
                if input_ceiling or output_ceiling: raise ValueError('Tool cannot reserve model usage')
                tool=self._one(c,'SELECT enabled FROM governance_runtime_tool WHERE employee_code=? AND tool_name=?'+('' if self.sqlite else ' FOR SHARE'),(self.employee,target))
                if not tool or not tool['enabled']: self._deny(c,'TOOL_NOT_ALLOWED',run)
                if totals['tools']>=p['max_tool_calls']: self._deny(c,'TOOL_CALL_LIMIT',run)
            else:
                if totals['llms']>=p['max_llm_calls']: self._deny(c,'LLM_CALL_LIMIT',run)
                outstanding=self._one(c,"""SELECT COUNT(*) AS n FROM governance_runtime_call c JOIN governance_runtime_run r ON r.run_id=c.run_id
                  WHERE r.employee_code=? AND c.kind='LLM' AND (c.state IN ('UNCERTAIN','OVERRUN') OR (c.state='RESERVED' AND c.usage_day<>?))""",(self.employee,day))['n']
                if outstanding: self._deny(c,'MODEL_USAGE_RECONCILIATION_REQUIRED',run)
                price=self._one(c,'SELECT * FROM governance_runtime_price WHERE model_name=?'+('' if self.sqlite else ' FOR SHARE'),(target,))
                if not price or not price['enabled']: self._deny(c,'MODEL_PRICE_MISSING',run)
                rates=tuple(price[k] for k in ('input_rate','output_rate','cache_write_rate','cache_read_rate')); version=price['price_version']
                tokens,cost=ceiling(input_ceiling,output_ceiling,rates)
                daily=self._one(c,"""SELECT COALESCE(SUM(COALESCE(c.actual_cost,c.reserved_cost)),0) AS cost
                   FROM governance_runtime_call c JOIN governance_runtime_run r ON r.run_id=c.run_id WHERE r.employee_code=? AND c.usage_day=?""",(self.employee,day))['cost']
                if totals['tokens']+tokens>p['max_tokens']: self._deny(c,'TOKEN_LIMIT',run)
                if totals['cost']+cost>p['max_run_nano_usd']: self._deny(c,'RUN_COST_LIMIT',run)
                if daily+cost>p['max_day_nano_usd']: self._deny(c,'DAILY_COST_LIMIT',run)
            self._q(c,"""INSERT INTO governance_runtime_call(call_id,run_id,kind,target,usage_day,state,reserved_tokens,reserved_cost,input_ceiling,output_ceiling,price_version,input_rate,output_rate,cache_write_rate,cache_read_rate,policy_version)
             VALUES(?,?,?,?,?,'RESERVED',?,?,?,?,?,?,?,?,?,?)""",(call,run,kind,target,day,tokens,cost,input_ceiling,output_ceiling,version,*rates,p['policy_version']))
            self._event(c,'CALL_RESERVED','ADMITTED',run,call)
        return call
    def settle(self,run,call,state,usage=None):
        identifier(run,64); identifier(call,64)
        if state not in ('SUCCEEDED','FAILED','UNCERTAIN'): raise ValueError('Invalid settlement state')
        with self._tx() as c:
            self._policy(c)
            row=self._one(c,'SELECT c.* FROM governance_runtime_call c JOIN governance_runtime_run r ON r.run_id=c.run_id WHERE c.call_id=? AND c.run_id=? AND r.employee_code=?',(call,run,self.employee))
            if not row or row['state']!='RESERVED': self._deny(c,'CALL_NOT_RESERVED',run)
            tokens=cost=None; parts=(None,)*4
            if row['kind']=='TOOL':
                if usage is not None: raise ValueError('Tool usage must be absent')
                tokens=cost=0
            elif usage is not None:
                parts=tuple(usage)
                tokens,cost=price_usage(parts,tuple(row[k] for k in ('input_rate','output_rate','cache_write_rate','cache_read_rate')))
                if sum(parts[i] for i in (0,2,3))>row['input_ceiling'] or parts[1]>row['output_ceiling'] or tokens>row['reserved_tokens'] or cost>row['reserved_cost']:
                    state='OVERRUN'
            else:
                # Never infer zero billing from an error or absent provider usage.
                state='UNCERTAIN'
            self._q(c,'UPDATE governance_runtime_call SET state=?,actual_tokens=?,actual_cost=?,input_tokens=?,output_tokens=?,cache_write_tokens=?,cache_read_tokens=? WHERE call_id=?',(state,tokens,cost,*parts,call))
            self._event(c,'CALL_SETTLED',state,run,call)
        return state
    def finish(self,run,success):
        identifier(run,64)
        if type(success) is not bool: raise ValueError('Expected boolean')
        with self._tx() as c:
            self._policy(c); self._run(c,run)
            bad=self._one(c,"SELECT COUNT(*) AS n FROM governance_runtime_call WHERE run_id=? AND state<>'SUCCEEDED'",(run,))['n']
            state='SUCCEEDED' if success and not bad else 'FAILED'
            self._q(c,'UPDATE governance_runtime_run SET state=? WHERE run_id=?',(state,run)); self._event(c,'RUN_FINISHED',state,run)
        return state
    def summary(self,run):
        identifier(run,64)
        with self._tx() as c:
            row=self._one(c,'SELECT * FROM governance_runtime_run WHERE run_id=? AND employee_code=?',(run,self.employee))
            if row is None: raise ValueError('Unknown run')
            cur=self._q(c,'SELECT kind,target,state,reserved_tokens,reserved_cost,actual_tokens,actual_cost,price_version FROM governance_runtime_call WHERE run_id=? ORDER BY call_id',(run,))
            row['calls']=[dict(r) for r in cur.fetchall()]
        return row

class Guard:
    """Wrap call boundaries, never retry an operation or swallow a ledger failure."""
    def __init__(self,ledger,run): self.ledger=ledger; self.run=run
    async def tool(self,target,fn):
        call=self.ledger.reserve(self.run,'TOOL',target)
        try: result=await fn()
        except BaseException:
            self.ledger.settle(self.run,call,'UNCERTAIN'); raise
        self.ledger.settle(self.run,call,'SUCCEEDED'); return result
    def command(self,target,fn):
        """Guard a Step 113 synchronous tool callback; explicit rejection is not success."""
        call=self.ledger.reserve(self.run,'TOOL',target)
        try: result=fn()
        except BaseException:
            self.ledger.settle(self.run,call,'UNCERTAIN'); raise
        state=('SUCCEEDED' if result.get('success') is True else 'UNCERTAIN' if result.get('outcomeUnknown') is True else 'FAILED') if isinstance(result,dict) else 'UNCERTAIN'
        self.ledger.settle(self.run,call,state); return result
    def model(self,target,fn,*,input_ceiling,output_ceiling,usage_of):
        call=self.ledger.reserve(self.run,'LLM',target,input_ceiling=input_ceiling,output_ceiling=output_ceiling)
        try:
            result=fn(); usage=usage_of(result)
        except BaseException:
            self.ledger.settle(self.run,call,'UNCERTAIN'); raise
        try:
            if usage is not None: price_usage(usage,(0,0,0,0))
        except (TypeError,ValueError):
            self.ledger.settle(self.run,call,'UNCERTAIN'); raise
        state=self.ledger.settle(self.run,call,'SUCCEEDED',usage)
        if state!='SUCCEEDED': raise Denied('MODEL_USAGE_NOT_WITHIN_RESERVATION')
        return result
