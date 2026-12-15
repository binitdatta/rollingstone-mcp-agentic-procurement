"""Step 114 console adapter. Fixed read queries; all business writes via existing MCP/REST."""
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from alex_purchase_workflow import Journal, plan
from replenishment_engine import assess

SCENARIOS={'A':60,'B':80,'C':10}
QUERIES={
 'budget':"SELECT JSON_OBJECT('available',CAST(available_amount AS CHAR),'reserved',CAST(reserved_amount AS CHAR),'committed',CAST(committed_amount AS CHAR),'allocated',CAST(allocated_amount AS CHAR),'currency',currency) FROM v_procurement_budget_availability ORDER BY id",
 'requisitions':"SELECT JSON_OBJECT('number',r.requisition_number,'status',r.status,'sku',l.product_sku,'quantity',l.requested_qty,'amount',CAST(l.estimated_amount AS CHAR),'correlation',r.correlation_id) FROM purchase_requisition r JOIN purchase_requisition_line l ON l.requisition_id=r.id ORDER BY r.id DESC LIMIT 100",
 'orders':"SELECT JSON_OBJECT('number',po_number,'status',status,'quantity',ordered_qty,'amount',CAST(order_amount AS CHAR),'issuedAt',issued_at,'correlation',correlation_id) FROM v_purchase_order_summary ORDER BY id DESC LIMIT 100",
 'approvals':"SELECT JSON_OBJECT('id',a.id,'po',p.po_number,'status',a.status,'originalRole',a.required_role_snapshot,'effectiveRole',COALESCE((SELECT e.next_role FROM procurement_approval_escalation e WHERE e.approval_request_id=a.id ORDER BY e.id DESC LIMIT 1),a.required_role_snapshot),'requiredVotes',a.required_approvals_snapshot,'votes',(SELECT COUNT(*) FROM approval_history h WHERE h.approval_request_id=a.id AND h.decision='APPROVED'),'amount',CAST(a.amount_snapshot AS CHAR)) FROM approval_request a JOIN purchase_order p ON p.id=a.purchase_order_id ORDER BY a.id DESC LIMIT 100",
 'authority':"SELECT JSON_OBJECT('actor',actor_subject,'version',policy_version,'autonomousQty',autonomous_qty,'autonomousAmount',CAST(autonomous_amount AS CHAR),'managerQty',manager_qty,'managerAmount',CAST(manager_amount AS CHAR),'directorQty',director_qty,'directorAmount',CAST(director_amount AS CHAR),'enabled',enabled,'currency',currency,'uom',uom) FROM procurement_doa_policy ORDER BY id LIMIT 100",
 'risk':"SELECT JSON_OBJECT('offer',offer_code,'risk',risk,'version',offer_version,'expires',valid_until,'evidence',evidence_ref) FROM procurement_doa_risk ORDER BY offer_code LIMIT 100",
 'grants':"SELECT JSON_OBJECT('offer',offer_code,'policy',doa_policy_id,'version',doa_policy_version,'enabled',enabled,'expires',valid_until,'approvedBy',approved_by) FROM procurement_issuance_grant ORDER BY id LIMIT 100",
 'audit':"SELECT JSON_OBJECT('operation',operation,'resource',resource_ref,'actor',actor_subject,'client',authorized_client,'previous',previous_status,'new',new_status,'correlation',correlation_id,'time',created_at,'evidence',evidence) FROM procurement_transaction_audit ORDER BY id DESC LIMIT 100",
 'evaluations':"SELECT JSON_OBJECT('poId',purchase_order_id,'policyVersion',policy_version,'decision',decision,'role',required_role,'correlation',correlation_id,'evidence',evidence) FROM procurement_doa_evaluation ORDER BY purchase_order_id DESC LIMIT 100",
 'votes':"SELECT JSON_OBJECT('approvalId',approval_request_id,'decision',decision,'actor',decided_by,'comment',decision_comment,'correlation',correlation_id) FROM approval_history ORDER BY id DESC LIMIT 100",
 'issuance':"SELECT JSON_OBJECT('poId',purchase_order_id,'mode',authorization_mode,'actor',actor_subject,'correlation',correlation_id,'payload',payload) FROM procurement_issuance_outbox ORDER BY purchase_order_id DESC LIMIT 100",
 'notifications':"SELECT JSON_OBJECT('approvalId',approval_request_id,'event',event_type,'correlation',correlation_id,'payload',payload) FROM procurement_approval_outbox ORDER BY id DESC LIMIT 100",
}


def validate_live_form(f):
    warehouse=f.get('warehouse','');sku=f.get('sku','');currency=f.get('currency','')
    if not re.fullmatch(r'[A-Z0-9_-]{1,30}',warehouse) or not re.fullmatch(r'[A-Z0-9_-]{1,40}',sku) or not re.fullmatch(r'[A-Z]{3}',currency): raise ValueError('Use valid uppercase warehouse, SKU and ISO currency codes')
    return warehouse,sku,currency


def synthetic_report(scenario,available):
    if scenario not in SCENARIOS: raise ValueError('Unknown scenario')
    qty=SCENARIOS[scenario]; day=dt.datetime.now(dt.timezone.utc).date()
    common={'warehouseCode':'TEST109-DC','productSku':'TEST109-SKU-'+scenario}
    candidate={**common,'availableQty':0,'targetStockQty':qty,'reorderPointQty':10,'safetyStockQty':5,'grossReplenishmentQty':qty}
    policy={**common,'enabled':True,'targetStockQty':qty,'reorderPointQty':10,'safetyStockQty':5,'orderMultiple':10,'planningLeadDays':7}
    inventory={**common,'availableQty':0,'uom':'EA'}
    supplier={'supplierCode':'TEST109-SUP','status':'ACTIVE','qualificationStatus':'QUALIFIED','riskLevel':'LOW'}
    hist={**common,'poNumber':'SYNTHETIC-HISTORY','lineNumber':1,'supplierCode':'TEST109-SUP','status':'CLOSED','uom':'EA','unitPrice':'10.00'}
    header={'poNumber':'SYNTHETIC-HISTORY','warehouseCode':'TEST109-DC','supplierCode':'TEST109-SUP','status':'CLOSED','currency':'USD','orderDate':day.isoformat()}
    budget={'warehouseCode':'TEST109-DC','currency':'USD','status':'OPEN','budgetCode':'TEST109-BUDGET','periodStart':day.isoformat(),'periodEnd':(day+dt.timedelta(days=30)).isoformat(),'availableAmount':str(available)}
    return assess(candidate,policy,inventory,[],[],[],[supplier],[hist],[header],[budget],[],as_of=day),{**common,'uom':'EA','offerCode':'TEST109-'+scenario}


class Backend:
    def __init__(self,out,read_sql,call,human_api,humans,employee_api,live_assessment):
        self.out=Path(out);self.read_sql=read_sql;self.call=call;self.human_api=human_api;self.humans=humans;self.employee_api=employee_api;self.live_assessment=live_assessment
        self.journal=Journal(self.out/'manual-checkpoints.sqlite3')
        self.journal.db.execute('CREATE TABLE IF NOT EXISTS manual_preview(scenario TEXT PRIMARY KEY, id TEXT UNIQUE NOT NULL, payload TEXT NOT NULL, cancelled TEXT)')
        self.journal.db.commit()
    def close(self): self.journal.close()
    def rows(self,key): return [json.loads(x) for x in self.read_sql(QUERIES[key]).splitlines() if x.strip()]
    def snapshot(self): return {k:self.rows(k) for k in QUERIES}
    def employees(self): return self.employee_api()
    def human_options(self): return [{'username':h['username'],'label':f"Approver {i+1} — {h['username']}"} for i,h in enumerate(self.humans[:3])]
    def intents(self):
        rows=self.journal.db.execute('SELECT m.scenario,m.id,m.payload,i.draft,i.outcome,m.cancelled FROM manual_preview m LEFT JOIN intent i ON i.id=m.id ORDER BY m.scenario').fetchall()
        return [{'scenario':r[0],'id':r[1],'intent':json.loads(r[2]),'draft':json.loads(r[3]) if r[3] else None,'outcome':json.loads(r[4]) if r[4] else None,'cancelled':json.loads(r[5]) if r[5] else None} for r in rows]
    def get_intent(self,key):
        if not re.fullmatch(r'[0-9a-f]{64}',key): raise ValueError('Invalid occurrence')
        item=next((x for x in self.intents() if x['id']==key),None)
        if item is None: raise ValueError('Unknown occurrence')
        return item
    def preview(self,scenario):
        if scenario not in SCENARIOS: raise ValueError('Unknown scenario')
        existing=next((x for x in self.intents() if x['scenario']==scenario),None)
        if existing: return {'message':'Existing frozen occurrence retained','id':existing['id'],'assessment':existing['intent']['assessment']}
        budget=self.rows('budget')
        if len(budget)!=1: raise RuntimeError('Expected exactly one synthetic budget')
        report,offer=synthetic_report(scenario,budget[0]['available'])
        frozen=plan(report,offer,'manual-step114-'+self.out.name+'-'+scenario)
        with self.journal.db: self.journal.db.execute('INSERT INTO manual_preview(scenario,id,payload) VALUES(?,?,?)',(scenario,frozen['id'],json.dumps(frozen,sort_keys=True,allow_nan=False)))
        return {'message':'Read-only calculation; no requisition created','id':frozen['id'],'assessment':report}
    def action(self,path,f):
        if path=='/assessment': return self.live_assessment(*validate_live_form(f))
        if path=='/preview': return self.preview(f.get('scenario',''))
        if path in ('/execute','/cancel'):
            if f.get('confirm')!=('SANDBOX' if path=='/execute' else 'CANCEL'): raise ValueError('Explicit confirmation required')
            item=self.get_intent(f.get('id',''))
            if item['cancelled']:
                if path=='/cancel': return item['cancelled']
                raise ValueError('Cancelled occurrence cannot be executed')
            if path=='/execute': return self.journal.run(item['intent'],self.call)
            if not item['draft']: raise ValueError('No confirmed draft checkpoint; reconcile first')
            if item['outcome'] and item['outcome'].get('status')=='ISSUED': raise ValueError('Issued order cannot be cancelled here')
            result=self.call('cancel_purchase_requisition',{'requisition_number':item['draft']['requisitionNumber'],'idempotency_key':'c-'+item['id']})
            if result.get('success') is not True: raise RuntimeError('Cancellation not confirmed; inspect current state, reuse original key: '+str(result.get('errorCode','UNKNOWN')))
            with self.journal.db: self.journal.db.execute('UPDATE manual_preview SET cancelled=? WHERE id=?',(json.dumps(result['data'],sort_keys=True),item['id']))
            return result['data']
        if path in ('/inbox','/decision'):
            username=f.get('username',''); password=f.get('password','')
            actor=next((x for x in self.humans[:3] if x['username']==username),None)
            if actor is None or not password or len(password)>512: raise ValueError('Invalid disposable human credentials')
            if path=='/inbox': return self.human_api(actor,password,'GET','/api/v1/procurement/approvals/inbox',None,None)
            if f.get('confirm')!='SANDBOX': raise ValueError('Explicit confirmation required')
            rid=f.get('request_id',''); action=f.get('action',''); key=f.get('key',''); comment=f.get('comment','').strip()
            if not re.fullmatch(r'[1-9][0-9]{0,17}',rid) or action not in ('APPROVE','REJECT','ESCALATE') or not re.fullmatch(r'[A-Za-z0-9._:-]{8,64}',key) or not 1<=len(comment)<=500: raise ValueError('Invalid approval request, action, key or comment')
            return self.human_api(actor,password,'POST','/api/v1/procurement/approvals/'+rid+'/decision',key,{'action':action,'comment':comment})
        raise ValueError('Unsupported operation')


def run_live_assessment(warehouse,sku,currency):
    # Fixed executable and argv. The Step 108 process uses the existing .env; no secret passed by UI.
    root=Path(__file__).resolve().parent
    p=subprocess.run([sys.executable,'-u',str(root/'alex_replenishment.py'),'--warehouse',warehouse,'--sku',sku,'--currency',currency],cwd=root,text=True,capture_output=True,timeout=150)
    if p.returncode: raise RuntimeError('Live assessment did not pass; inspect Alex MCP service and audit logs. No transaction was attempted.')
    match=re.search(r'^Evidence: (.+)$',p.stdout,re.M)
    if not match or 'PASS: LIVE READ-ONLY REPLENISHMENT ASSESSMENT' not in p.stdout: raise RuntimeError('Missing Step 108 success evidence')
    path=Path(match.group(1)).resolve(); directory=(Path.home()/'.rollingstone/replenishment').resolve()
    if path.parent!=directory or not re.fullmatch(r'alex-replenishment-[0-9a-f-]{36}\.json',path.name): raise RuntimeError('Unexpected evidence path')
    if path.stat().st_size>2_000_000: raise RuntimeError('Report exceeds console display bound')
    report=json.loads(path.read_text())
    if (report.get('warehouseCode'),report.get('productSku'),report.get('authorization'),report.get('purchases'))!=(warehouse,sku,'NOT_AUTHORIZED',0): raise RuntimeError('Unexpected assessment response')
    return {'report':{k:v for k,v in report.items() if k not in ('evidence','sourceCalls')},'evidenceFile':str(path)}
