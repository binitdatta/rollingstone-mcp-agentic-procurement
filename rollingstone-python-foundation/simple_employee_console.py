"""Additive operator UI for the isolated Step 114 lab; original console files untouched.
All writes use the original Backend; test approver credentials never leave the server.
"""
import hashlib
import json
from decimal import Decimal, InvalidOperation
from simple_console_http import Console, esc, dump, field, select

LABELS={'A':'Routine replenishment','B':'Replenishment requiring review','C':'Prohibited sourcing'}
ROLE={'procurement.approve':'Procurement approver','procurement.manager.approve':'Procurement manager','procurement.director.approve':'Procurement director','procurement.executive.approve':'Finance executive'}

def money(v, currency='USD'):
    try: return ('$' if currency=='USD' else str(currency)+' ')+format(Decimal(str(v)),',.2f')
    except (InvalidOperation,ValueError,TypeError): return 'Unavailable'

def unit_price(amount,qty,currency):
    try:
        q=Decimal(str(qty)); a=Decimal(str(amount))
        return money(a/q,currency) if q.is_finite() and a.is_finite() and q>0 else 'Unavailable'
    except (InvalidOperation,ValueError,TypeError,ZeroDivisionError): return 'Unavailable'

def approval_reason(evidence,role,required):
    policy=evidence.get('policy',{}); reasons=[]
    for label,key,limit,formatter in [('quantity','aggregateQuantity','autonomous_qty',str),('financial exposure','aggregateAmount','autonomous_amount',money)]:
        try:
            value=Decimal(str(evidence[key])); ceiling=Decimal(str(policy[limit]))
            if value>ceiling: reasons.append(f'Aggregate {label} {formatter(value)} exceeds Alex’s limit of {formatter(ceiling)}.')
        except (KeyError,InvalidOperation,TypeError,ValueError): pass
    risk=evidence.get('riskEvidence',{}).get('risk')
    if risk and risk!='CLEAR': reasons.append('Sourcing risk requires review: '+str(risk)+'.')
    reasons.append('The procurement service requires '+ROLE.get(role,role or 'human review')+' approval and '+str(required)+' independent vote(s).')
    return ' '.join(reasons)

def hidden(name,value): return f'<input type="hidden" name="{esc(name)}" value="{esc(value)}">'
def detail(value): return '<details><summary>Technical evidence</summary><pre>'+dump(value)+'</pre></details>'
def metric(label,value): return '<div class="metric">'+esc(label)+'<b>'+esc(value)+'</b></div>'
def facts(rows): return '<dl class="facts">'+''.join('<div><dt>'+esc(k)+'</dt><dd>'+esc(v)+'</dd></div>' for k,v in rows)+'</dl>'
def pill(s):
    c='good' if s in ('ISSUED','APPROVED') else 'bad' if s in ('BLOCKED','REJECTED','CANCELLED') else 'pending'
    return '<span class="pill '+c+'">'+esc(s.replace('_',' ').title())+'</span>'

class SimpleConsole(Console):
    def __init__(self,backend,password=None):
        super().__init__(backend,password)
        self.identity=0
        db=backend.journal.db
        db.execute('CREATE TABLE IF NOT EXISTS simple_case(scenario TEXT PRIMARY KEY, status TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS simple_vote(actor TEXT NOT NULL, request_id INTEGER NOT NULL, command_key TEXT NOT NULL, payload TEXT NOT NULL, result TEXT, PRIMARY KEY(actor,request_id))')
        db.commit()
    def actor(self): return self.backend.humans[self.identity]
    def inbox(self):
        h=self.actor(); rows=self.backend.action('/inbox',{'username':h['username'],'password':h['password']})
        if not isinstance(rows,list) or any(not isinstance(r,dict) or type(r.get('id')) is not int or r['id']<=0 for r in rows): raise RuntimeError('Invalid inbox response')
        return rows
    def case_states(self): return dict(self.backend.journal.db.execute('SELECT scenario,status FROM simple_case'))
    def run_lab(self):
        b=self.backend; db=b.journal.db
        for case in ('A','B','C'):
            if self.case_states().get(case)=='BLOCKED': continue
            item=next((x for x in b.intents() if x['scenario']==case),None)
            if item and (item['outcome'] or item['cancelled']): continue
            preview=b.preview(case)
            before_orders=b.rows('orders'); before_budget=b.rows('budget')
            try: b.action('/execute',{'id':preview['id'],'confirm':'SANDBOX'})
            except RuntimeError as e:
                # Only the expected, definitive 409 on the preclassified prohibited offer.
                # Verify the persisted draft, authoritative risk and absence of a PO for it.
                item=b.get_intent(preview['id'])
                risk=b.rows('risk'); orders=b.rows('orders')
                if (case=='C' and str(e).startswith('Command not confirmed: PROCUREMENT_HTTP_409;')
                    and item['draft'] and not item['outcome']
                    and any(r.get('offer')=='TEST109-C' and r.get('risk')=='BLOCK' for r in risk)
                    and orders==before_orders and b.rows('budget')==before_budget):
                    with db: db.execute("INSERT OR REPLACE INTO simple_case VALUES(?, 'BLOCKED')",(case,))
                else: raise
        return {'message':'Lab workflow completed. Review any requests awaiting approval.'}
    def vote(self,f):
        h=self.actor(); actor=h['username'];
        if f.get('identity')!=str(self.identity): raise ValueError('Approver changed; reload the inbox')
        rid=f.get('request_id',''); action=f.get('action',''); comment=f.get('comment','').strip() or 'Reviewed synthetic procurement evidence'
        if not rid.isascii() or not rid.isdecimal() or not 1<=len(rid)<=18 or int(rid)<=0 or action not in ('APPROVE','REJECT','ESCALATE') or len(comment)>500: raise ValueError('Invalid decision')
        rid=int(rid); db=self.backend.journal.db
        row=db.execute('SELECT command_key,payload,result FROM simple_vote WHERE actor=? AND request_id=?',(actor,rid)).fetchone()
        payload=json.dumps({'action':action,'comment':comment},sort_keys=True)
        if row:
            if row[1]!=payload: raise ValueError('Original decision must be reconciled unchanged')
            if row[2]: return json.loads(row[2])
            key=row[0]
        else:
            if not any(r['id']==rid for r in self.inbox()): raise ValueError('Request is not in the selected approver inbox')
            # Stable key stored before dispatch, never exposed as an input.
            key='vote-'+hashlib.sha256((actor+':'+str(rid)).encode()).hexdigest()[:40]
            with db: db.execute('INSERT INTO simple_vote VALUES(?,?,?,?,NULL)',(actor,rid,key,payload))
        result=self.backend.action('/decision',{'username':actor,'password':h['password'],'request_id':str(rid),'action':action,'comment':comment,'key':key,'confirm':'SANDBOX'})
        with db: db.execute('UPDATE simple_vote SET result=? WHERE actor=? AND request_id=?',(json.dumps(result,default=str),actor,rid))
        return result
    def dispatch(self,path,f):
        if path=='/simple/run': return self.run_lab()
        if path=='/simple/identity':
            i=f.get('identity','')
            if i not in ('0','1','2') or int(i)>=len(self.backend.humans): raise ValueError('Unknown test identity')
            self.identity=int(i);return None
        if path=='/simple/vote': return self.vote(f)
        if path=='/simple/live': return self.backend.action('/assessment',f)
        raise ValueError('Unknown action')
    def page(self,title,body,csrf=None):
        page=super().page(title,body,csrf)
        if csrf is not None:
            page=page.replace('<nav>','<nav><a href="/simple">Simple workspace</a><a href="/simple/approvals">Approval inbox</a><a href="/simple/activity">Activity</a><a href="/simple/assessment">Live assessment (simple)</a><a href="/">Advanced console</a>',1)
        return page.replace('Step 114 · Local operator console','Step 117 · Simple &amp; advanced').replace('</style>', '''.simple{max-width:960px;margin:auto}.simple section{padding:24px}.simple .facts{margin:12px 0 20px}.facts div{display:flex;justify-content:space-between;gap:20px;border-bottom:1px solid #e5e7eb;padding:9px 0}.facts dt{color:#526174}.facts dd{margin:0;text-align:right;font-weight:600}.pill{display:inline-block;padding:4px 11px;border-radius:20px;font-size:13px;font-weight:650}.good{background:#e3f3e9;color:#166534}.bad{background:#fce8e8;color:#991b1b}.pending{background:#fff2d8;color:#854d0e}.simple .approve{background:#17783a}.simple .reject{background:#b91c1c}.simple .escalate{background:#fff;color:#25364c;border:1px solid #aebdce}.simple .actions{display:flex;gap:10px;flex-wrap:wrap}.simple .actions button{flex:1}.simple h2{margin-bottom:5px}.simple .muted{font-size:14px}.simple .hero{background:#fff}.simple textarea{min-height:75px}.simple .notice{background:#edf3fb;border-color:#cbd9ea}.simple .error{background:#fceaea;border-color:#e2a8a8}.simple .timeline{border-left:2px solid #ccd7e5;padding-left:18px}.simple .timeline p{margin:0 0 18px}</style>''')
    def render(self,path,csrf,result=None,error=None):
        if not path.startswith('/simple'): return super().render(path,csrf,result,error)
        b=self.backend; note='<div class="notice error">'+esc(error)+'</div>' if error else ''
        if path=='/simple':
            budget=b.rows('budget')[0]; orders=b.rows('orders'); approvals=b.rows('approvals'); states=self.case_states()
            body='<div class="notice"><b>Demonstration workspace.</b> Real MCP, REST and MySQL transactions on isolated synthetic data. No supplier transmission. <a href="/simple/assessment">Assess live inventory (read-only)</a>.</div><section class="hero"><h2>Alex · AI Procurement Employee</h2><p>Run the complete purchasing lab in one action. Alex evaluates three seeded requirements, issues permitted purchases and routes exceptions for human review.</p>'+self.form('/simple/run',csrf,'','Run Alex now — sandbox')+'<p class="muted">Repeating this action reconciles original intents; it does not create replacement orders.</p></section><section><h2>Procurement budget</h2><div class="grid">'+''.join(metric(label,money(budget.get(k),budget.get('currency','USD'))) for k,label in [('available','Available'),('reserved','Reserved'),('committed','Committed')])+'</div><p><a href="/simple/approvals">Review pending approvals ('+str(sum(a.get('status')=='PENDING' for a in approvals))+')</a></p></section>'
            for item in b.intents():
                case=item['scenario']; out=item['outcome'] or {}; order=next((o for o in orders if o.get('number')==out.get('poNumber')),{}); status=states.get(case) or ('CANCELLED' if item['cancelled'] else order.get('status') or out.get('status') or 'RECONCILE_REQUIRED'); q=item['intent']['assessment']['conservativeRoundedQty']; amount=order.get('amount',out.get('committedAmount',out.get('reservedAmount',q*10)))
                reason={'ISSUED':'Purchase order issued under applicable authority.','PENDING_APPROVAL':'Human approval required before issuance.','BLOCKED':'Backend rejected the prohibited sourcing request; no purchase issued.','RECONCILE_REQUIRED':'Outcome not confirmed. Use Run Alex now to reconcile the original intent.'}.get(status,'See current business state.')
                body+='<section><h2>'+esc(LABELS[case])+'</h2>'+pill(status)+'<p>'+esc(reason)+'</p>'+facts([('Product',item['intent']['assessment']['productSku']),('Quantity',q),('Purchase value / estimate',money(amount))])+('<p><a href="/simple/approvals">Open approval inbox</a></p>' if status=='PENDING_APPROVAL' else '')+detail({'intent':item,'currentOrder':order})+'</section>'
            if result: body='<div class="notice">'+esc(result.get('message','Operation completed'))+'</div>'+body
            title='Alex workspace'
        elif path=='/simple/approvals':
            h=self.actor(); inbox=self.inbox(); votes=b.rows('votes'); orders=b.rows('orders'); approvals=b.rows('approvals'); intents=b.intents(); budget=b.rows('budget')[0]; own=h.get('subject'); already={v.get('approvalId') for v in votes if own and v.get('actor')==own}; db=b.journal.db
            body='<div class="notice"><b>Disposable demonstration identities.</b> Select a test approver. The server obtains a genuine Keycloak JWT using that identity. This is not production SSO.</div><section>'+self.form('/simple/identity',csrf,select('identity','Act as demo approver',[(str(i),'Approver '+str(i+1)+(' (current)' if i==self.identity else '')) for i in range(min(3,len(b.humans)))]),'Switch approver')+'<p>Current: <b>Approver '+str(self.identity+1)+'</b> · '+esc(', '.join(ROLE.get(x,x) for x in sorted(h.get('roles',[]))))+'</p></section>'
            if result: body+='<div class="notice">Decision recorded. '+esc(str(result.get('status',''))).replace('_',' ')+' '+esc(str(result.get('approvalsReceived','')))+'/'+esc(str(result.get('requiredApprovals','')))+' approvals.</div>'
            pending_retry=db.execute('SELECT request_id,payload FROM simple_vote WHERE actor=? AND result IS NULL',(h['username'],)).fetchall()
            for rid,payload in pending_retry:
                p=json.loads(payload);body+='<section><h2>Decision awaiting reconciliation</h2><p>Retry the original decision only. No new vote will be created.</p>'+self.form('/simple/vote',csrf,hidden('identity',self.identity)+hidden('request_id',rid)+hidden('action',p['action'])+hidden('comment',p['comment']),'Reconcile '+p['action'].lower())+'</section>'
            pending_ids={r[0] for r in pending_retry}; cards=0
            for r in inbox:
                rid=r['id']; po=r.get('po_number'); a=next((x for x in approvals if x.get('id')==rid),{}); order=next((x for x in orders if x.get('number')==po),{}); item=next((x for x in intents if (x.get('outcome') or {}).get('poNumber')==po),{}); report=item.get('intent',{}).get('assessment',{}); out=item.get('outcome') or {}; evidence=out.get('doaEvidence',{}); policy=evidence.get('policy',{}); qty=order.get('quantity',report.get('conservativeRoundedQty','Unavailable')); amount=r.get('amount_snapshot',a.get('amount')); currency=r.get('currency','USD'); role=r.get('effectiveRole',a.get('effectiveRole')); received=r.get('approvalsReceived',a.get('votes',0)); required=r.get('required_approvals_snapshot',a.get('requiredVotes','?')); cards+=1
                body+='<section><h2>Purchase request from Alex</h2><p>'+esc(report.get('productSku','Purchase order '+str(po)))+' · '+esc(r.get('warehouse_code','Test warehouse'))+'</p>'+pill('PENDING_APPROVAL')+facts([('Required quantity',qty),('Estimated unit price',unit_price(amount,qty,currency)),('Total purchase amount',money(amount,currency)),('Available budget',money(budget.get('available'),currency)),('Required authority',ROLE.get(role,role or 'Unavailable')),('Approval progress',str(received)+' of '+str(required)),('Alex quantity limit',policy.get('autonomous_qty','See authority policy')),('Alex financial limit',money(policy.get('autonomous_amount'),currency)),('Aggregate quantity',evidence.get('aggregateQuantity','Unavailable')),('Aggregate financial exposure',money(evidence.get('aggregateAmount'),currency))])+'<h3>Reason for requesting approval</h3><p>'+esc(approval_reason(evidence,role,required))+'</p>'
                if rid in already or rid in pending_ids or db.execute('SELECT 1 FROM simple_vote WHERE actor=? AND request_id=?',(h['username'],rid)).fetchone(): body+='<p class="muted">This identity has already recorded a decision or has one awaiting reconciliation. Switch to another authorized approver.</p>'
                else:
                    body+='<form method="post" action="/simple/vote">'+hidden('csrf',csrf)+hidden('identity',self.identity)+hidden('request_id',rid)+'<label>Business review comments<textarea name="comment" maxlength="500" placeholder="Optional review comments"></textarea></label><div class="actions"><button class="approve" name="action" value="APPROVE">Approve</button><button class="reject" name="action" value="REJECT">Reject</button><button class="escalate" name="action" value="ESCALATE">Escalate</button></div></form>'
                body+=detail({'approval':r,'order':order,'submission':out})+'</section>'
            if not cards: body+='<section><h2>No pending approvals</h2><p>There are no requests available to this identity. <a href="/simple">Return to Alex workspace</a> to run the purchasing lab.</p></section>'
            title='My approval inbox'
        elif path=='/simple/assessment':
            body='<section><h2>Assess actual enterprise inventory</h2><p>Live four-domain MCP assessment. No purchasing or authority changes.</p>'+self.form('/simple/live',csrf,'<div class="grid">'+field('warehouse','Warehouse','DC-ATL',extra='required')+field('sku','Product SKU','SKU-10003',extra='required')+field('currency','Currency','USD',extra='required')+'</div>','Run live assessment')+'</section>'
            if result:
                r=result.get('report',{});body+='<section><h2>Replenishment recommendation</h2>'+facts([('SKU',r.get('productSku')),('Warehouse',r.get('warehouseCode')),('Available inventory',r.get('availableQty')),('Target stock',r.get('targetQty')),('Net conservative requirement',r.get('conservativeRoundedQty')),('Budget',r.get('budgetStatus')),('Risks',', '.join(r.get('flags',[])) or 'None reported'),('Decision',r.get('decision')),('Authorization','Read-only — no purchase authorized')])+detail(result)+'</section>'
            title='Live replenishment assessment'
        else:
            rows=b.rows('audit');body='<section><h2>Business activity</h2><div class="timeline">'+''.join('<p><b>'+esc(r.get('operation','Event')).replace('_',' ')+'</b><br>'+esc(r.get('resource',''))+' · '+esc(r.get('new',''))+'<br><small>'+esc(r.get('time',''))+'</small></p>' for r in rows)+'</div>'+('' if rows else '<p>No activity yet.</p>')+detail(rows)+'</section>';title='Execution activity'
        page=self.page(title,'<div class="simple">'+note+body+'</div>',csrf)
        start=page.index('<nav>'); end=page.index('</nav>',start)+6
        return page[:start]+'<nav><a href="/simple">Alex workspace</a><a href="/simple/approvals">Approval inbox</a><a href="/simple/assessment">Live assessment</a><a href="/simple/activity">Activity</a><a href="/">Advanced console</a></nav>'+page[end:]
