"""Durable deterministic purchase workflow. Caller supplies trusted assessment and approved offer mapping.
Only the isolated Step 113 runner enables issuance. Never infer sourcing from historical price.
"""
import hashlib
import json
import sqlite3
from datetime import date, timedelta, datetime, timezone
from pathlib import Path

CREATE='create_purchase_requisition'
SUBMIT='submit_purchase_requisition'


def plan(report, offer, occurrence):
    """Return a frozen intent from a fresh read-only assessment and curated offer mapping.
    Flags fail closed; operational risk review stays with the human, not this worker.
    Backend independently verifies the approved offer, monetary authority and budget.
    """
    if report.get('authorization')!='NOT_AUTHORIZED' or report.get('flags')!=[] or report.get('budgetStatus')!='ESTIMATED_SUFFICIENT':
        raise ValueError('Assessment requires review; no automatic submission')
    q=report.get('conservativeRoundedQty')
    if type(q) is not int or not 1<=q<=1_000_000: raise ValueError('Invalid purchase quantity')
    if any(report.get(k)!=offer.get(k) for k in ('warehouseCode','productSku','uom')): raise ValueError('Offer does not match assessment')
    if not isinstance(occurrence,str) or not occurrence: raise ValueError('Stable occurrence required')
    lead=report.get('planningLeadDays')
    if type(lead) is not int or not 1<=lead<=365: raise ValueError('Invalid planning lead time')
    asof=date.fromisoformat(report['asOf'])
    # UTC date used by Java offer validity and budget checks.
    if asof!=datetime.now(timezone.utc).date(): raise ValueError('Stale assessment')
    key=hashlib.sha256(json.dumps([occurrence,report['warehouseCode'],report['productSku']],separators=(',',':')).encode()).hexdigest()
    return {'id':key,'draft':{'offer_code':offer['offerCode'],'quantity':q,'required_by':(asof+timedelta(days=lead)).isoformat(),
            'justification':'Deterministic replenishment assessment; server validates sourcing and authority',
            'decision_reference':'STEP113-'+key,'idempotency_key':'d-'+key},'submit_key':'s-'+key,
            'assessment':report,'offer':offer}


class Journal:
    """Single-host durable checkpoint store. No background retry of uncertain transactions.
    On explicit resume, reuse the original keys and exact payload. No new intent on conflict.
    """
    def __init__(self,path):
        path=Path(path); path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        import os
        fd=os.open(path,os.O_CREAT|os.O_RDWR,0o600);os.fchmod(fd,0o600);os.close(fd)
        self.db=sqlite3.connect(path,timeout=10)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS intent(id TEXT PRIMARY KEY, payload TEXT NOT NULL, draft TEXT, outcome TEXT)')
        self.db.execute("CREATE TABLE IF NOT EXISTS scheduled_intent(id TEXT PRIMARY KEY, due_at INTEGER NOT NULL, payload TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('READY','RUNNING','DONE','RECONCILE')))")
        self.db.commit()
    def schedule(self,intent,due_at):
        if type(due_at) is not int or due_at<0: raise ValueError('Expected UTC epoch seconds')
        payload=json.dumps(intent,sort_keys=True,separators=(',',':'),allow_nan=False)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO scheduled_intent(id,due_at,payload,state) VALUES(?,?,?,'READY')",(intent['id'],due_at,payload))
            row=self.db.execute('SELECT due_at,payload FROM scheduled_intent WHERE id=?',(intent['id'],)).fetchone()
            if row!=(due_at,payload): raise ValueError('Scheduled occurrence already frozen with different inputs')
    def run_due(self,now,call):
        if type(now) is not int: raise ValueError('Expected UTC epoch seconds')
        # Claim exactly one eligible occurrence; a crash after claim requires explicit resume.
        self.db.execute('BEGIN IMMEDIATE')
        try:
            row=self.db.execute("SELECT id,payload FROM scheduled_intent WHERE state='READY' AND due_at<=? ORDER BY due_at,id LIMIT 1",(now,)).fetchone()
            if row: self.db.execute("UPDATE scheduled_intent SET state='RUNNING' WHERE id=?",(row[0],))
            self.db.commit()
        except BaseException:
            self.db.rollback();raise
        if row is None: return None
        return self._complete_scheduled(row,call)
    def resume(self,key,call):
        row=self.db.execute("SELECT id,payload FROM scheduled_intent WHERE id=? AND state IN ('RUNNING','RECONCILE','DONE')",(key,)).fetchone()
        if row is None: raise ValueError('No claimed occurrence to reconcile')
        return self._complete_scheduled(row,call)
    def _complete_scheduled(self,row,call):
        try: result=self.run(json.loads(row[1]),call)
        except BaseException:
            with self.db: self.db.execute("UPDATE scheduled_intent SET state='RECONCILE' WHERE id=? AND state<>'DONE'",(row[0],))
            raise
        with self.db: self.db.execute("UPDATE scheduled_intent SET state='DONE' WHERE id=?",(row[0],))
        return result
    def close(self): self.db.close()
    def run(self,intent,call):
        encoded=json.dumps(intent,sort_keys=True,separators=(',',':'),allow_nan=False)
        key=intent['id']
        # Local process serialization across the complete workflow, including remote calls.
        # Each stage is committed independently; a remote commit before local commit is recovered by server idempotency.
        import fcntl,os
        db_path=self.db.execute('PRAGMA database_list').fetchone()[2]
        fd=os.open(db_path+'.lock',os.O_CREAT|os.O_RDWR,0o600)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX)
            with self.db:
                self.db.execute('INSERT OR IGNORE INTO intent(id,payload) VALUES(?,?)',(key,encoded))
            saved,draft,outcome=self.db.execute('SELECT payload,draft,outcome FROM intent WHERE id=?',(key,)).fetchone()
            if saved!=encoded: raise ValueError('Occurrence reused with changed evidence; manual reconciliation required')
            if outcome: return json.loads(outcome)
            if date.fromisoformat(intent['assessment']['asOf'])!=datetime.now(timezone.utc).date():
                raise RuntimeError('Stale queued assessment; manual reconciliation required before new writes')
            def invoke(name,args):
                result=call(name,args)
                if result.get('success') is not True: raise RuntimeError('Command not confirmed: '+str(result.get('errorCode','UNKNOWN'))+'; retain original intent')
                return result['data']
            if draft is None:
                d=invoke(CREATE,intent['draft'])
                if d.get('status')!='DRAFT' or d.get('authorization')!='NOT_AUTHORIZED': raise RuntimeError('Unexpected draft result')
                draft=json.dumps(d,sort_keys=True)
                with self.db: self.db.execute('UPDATE intent SET draft=? WHERE id=?',(draft,key))
            number=json.loads(draft)['requisitionNumber']
            result=invoke(SUBMIT,{'requisition_number':number,'idempotency_key':intent['submit_key']})
            if result.get('requisitionNumber')!=number or (result.get('status'),result.get('authorization')) not in {('ISSUED','AUTONOMOUS_ISSUED'),('PENDING_APPROVAL','NOT_AUTHORIZED')}:
                raise RuntimeError('Unexpected submission result; reconcile original key')
            with self.db: self.db.execute('UPDATE intent SET outcome=? WHERE id=?',(json.dumps(result,sort_keys=True),key))
            return result
        finally:
            os.close(fd)
