"""Loopback-only operator console. No live writes; isolated procurement only."""
import hmac
import html
import json
import re
import secrets
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit


def esc(value): return html.escape(str(value), quote=True)

def dump(value): return esc(json.dumps(value, indent=2, default=str, ensure_ascii=False))

def field(name,label,value='',kind='text',extra=''):
    return f'<label>{esc(label)}<input name="{esc(name)}" type="{kind}" value="{esc(value)}" {extra}></label>'

def select(name,label,options):
    return f'<label>{esc(label)}<select name="{esc(name)}">'+''.join(f'<option value="{esc(k)}">{esc(v)}</option>' for k,v in options)+'</select></label>'

def table(rows):
    if not rows: return '<p class="muted">No records.</p>'
    if isinstance(rows,dict): rows=rows.get('items', [rows])
    if not rows: return '<p class="muted">No records.</p>'
    if not isinstance(rows,list) or not all(isinstance(r,dict) for r in rows): return '<pre>'+dump(rows)+'</pre>'
    keys=list(dict.fromkeys(k for row in rows for k in row))
    return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+esc(k)+'</th>' for k in keys)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(json.dumps(row.get(k),default=str) if isinstance(row.get(k),(dict,list)) else row.get(k,''))+'</td>' for k in keys)+'</tr>' for row in rows)+'</tbody></table></div>'

CSS='''*{box-sizing:border-box}body{margin:0;background:#f5f7fb;color:#152a43;font:15px/1.55 system-ui,sans-serif}header{background:#102858;color:#fff;padding:21px 5%;display:flex;align-items:center;justify-content:space-between;gap:20px}header strong{font-size:21px}nav{background:white;border-bottom:1px solid #dae2ee;padding:12px 5%;display:flex;gap:20px;flex-wrap:wrap}nav a{color:#2454a3;text-decoration:none;font-weight:650}main{max-width:1420px;margin:auto;padding:26px 4%}h1{font-size:28px;margin:0 0 12px}h2{font-size:20px;margin:0 0 14px}h3{font-size:16px}section{background:white;border:1px solid #dce4ee;border-radius:12px;padding:22px;margin:0 0 18px;box-shadow:0 3px 10px #233b5b08}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}.metric{background:#f1f5fa;border-radius:8px;padding:15px}.metric b{font-size:26px;display:block}.muted,small{color:#5a6c81}.notice{background:#fff4d9;border:1px solid #edd5a1;border-radius:8px;padding:12px;margin-bottom:16px}.success{background:#e9f7ef;border:1px solid #b3dfc3}.error{background:#fceaea;border:1px solid #e2a8a8}label{display:block;font-weight:600;margin:8px 0}input,select,textarea{display:block;width:100%;font:inherit;color:inherit;border:1px solid #aebdce;padding:8px 10px;border-radius:6px;background:white;margin-top:4px}button{font:inherit;font-weight:650;background:#2558a8;color:white;padding:9px 16px;border:0;border-radius:6px;cursor:pointer;margin:8px 0}button.secondary{background:#4a627c}button.danger{background:#9a3434}pre{background:#f0f4f9;border-radius:8px;padding:15px;white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.5 ui-monospace,monospace}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-size:13px}th,td{border-bottom:1px solid #e0e6ef;padding:8px;text-align:left;vertical-align:top;max-width:440px;overflow-wrap:anywhere}th{background:#edf2f8}a{color:#2454a3}details{margin:12px 0}summary{cursor:pointer;font-weight:600}footer{padding:16px 4%;color:#5a6c81} .inline{display:inline-block;margin-right:10px} @media(max-width:600px){header{display:block}main{padding:16px}section{padding:14px}}'''

class Console:
    def __init__(self, backend, password=None):
        self.backend=backend
        self.password=password or secrets.token_urlsafe(24)
        self.sessions={}
        self.origin=None
        

    def page(self, title, body, csrf=None):
        nav='' if csrf is None else '<nav><a href="/">Overview</a><a href="/employees">Live AI employee</a><a href="/assessment">Live assessment</a><a href="/purchase">Manual purchasing lab</a><a href="/approvals">Human approvals</a><a href="/evidence">Audit &amp; evidence</a></nav>'
        logout='' if csrf is None else self.form('/logout',csrf,'','Sign out')
        return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+esc(title)+' | RollingStone</title><style>'+CSS+'</style></head><body><header><strong>RollingStone | AI Workforce</strong><span>Step 114 · Local operator console</span></header>'+nav+'<main><h1>'+esc(title)+'</h1>'+body+logout+'</main><footer>Operational data is read-only. Purchasing lab uses temporary synthetic data; no supplier transmission.</footer></body></html>'

    def form(self,path,csrf,body,button,cls=''):
        return f'<form method="post" action="{esc(path)}"><input type="hidden" name="csrf" value="{esc(csrf)}">{body}<button class="{esc(cls)}">{esc(button)}</button></form>'

    def render(self,path,csrf,result=None,error=None):
        b=self.backend
        note=('<div class="notice error">'+esc(error)+'</div>') if error else ''
        if result is not None: note+='<section><h2>Latest operation result</h2><pre>'+dump(result)+'</pre></section>'
        if path=='/':
            data=b.snapshot(); budget=data['budget']; row=budget[0] if budget else {}
            body='<div class="notice"><b>Two separate environments.</b> Live Alex monitoring and assessments are read-only. All manual purchases and human decisions below use isolated synthetic inventory and a temporary procurement database.</div><section><h2>Purchasing lab · actual MySQL state</h2><div class="grid">'+''.join('<div class="metric">'+esc(label)+'<b>$'+esc(row.get(key,'—'))+'</b></div>' for key,label in [('available','Available'),('reserved','Reserved'),('committed','Committed')])+'</div><p>Start with scenario A, then B, then C. Use Human approvals to complete B.</p><a href="/purchase">Open manual purchasing lab</a></section><section><h2>Operational employee</h2><p>Read actual employee profile, responsibilities, schedules, authority policies, limits and execution history through the existing secured employee REST API.</p><a href="/employees">Open live employee directory</a></section><section><h2>Live replenishment assessment</h2><p>Run Alex’s four-domain MCP read-only assessment for any configured SKU and warehouse. No purchase is triggered.</p><a href="/assessment">Run assessment</a></section>'
            return self.page('Management overview',note+body,csrf)
        if path=='/employees':
            body='<div class="notice">Live employee service · port 8085 · read-only management credential. Configuration edits and emergency suspension are not enabled in this delivery.</div>'
            for label,data in b.employees().items():
                body+='<section><h2>'+esc(label)+'</h2>'+(table(data) if not isinstance(data,str) else '<p class="notice error">'+esc(data)+'</p>')+'</section>'
            return self.page('Live employee directory',note+body,csrf)
        if path=='/assessment':
            body='<section><h2>Run now — live, read-only</h2><p>Uses the existing Step 108 engine, Alex’s existing OAuth2 credentials and the four operational MCP servers. The browser waits for the assessment; no schedule or transaction is changed.</p>'+self.form('/assessment',csrf,'<div class="grid">'+field('warehouse','Warehouse','DC-ATL',extra='required maxlength="30"')+field('sku','Product SKU','SKU-10003',extra='required maxlength="40"')+field('currency','Currency','USD',extra='required maxlength="3"')+'</div>','Run live assessment')+'</section>'
            return self.page('Live replenishment assessment',body+note,csrf)
        if path=='/purchase':
            body='<div class="notice"><b>Isolated purchasing lab.</b> All transactions use TEST109-DC and synthetic sourcing. Scenario A: 60 units/$600, autonomous. Scenario B: 80 units/$800, two manager votes. Scenario C: 10 units, blocked risk. State is cumulative; execute A before B for the planned aggregate example.</div><section><h2>1 · Prepare a frozen purchasing intent</h2>'+self.form('/preview',csrf,select('scenario','Scenario',[('A','A — autonomous / 60 units'),('B','B — human approval / 80 units'),('C','C — prohibited / 10 units')]),'Calculate and preview')+'</section>'
            for item in b.intents():
                key=item['id']; outcome=item.get('outcome'); draft=item.get('draft'); state='Cancelled' if item.get('cancelled') else 'Completed submission' if outcome else 'Draft checkpoint saved' if draft else 'Prepared / may need reconciliation'
                report=item['intent']['assessment']; qty=report['conservativeRoundedQty']; body+='<section><h2>2 · '+esc(item['scenario'])+' · '+esc(state)+'</h2><div class="grid"><div class="metric">Net requirement<b>'+esc(qty)+' EA</b></div><div class="metric">Synthetic estimated amount<b>$'+esc(qty*10)+'</b></div><div class="metric">Source risk<b>'+('BLOCK' if item['scenario']=='C' else 'CLEAR')+'</b></div></div><p>Occurrence: <code>'+esc(key)+'</code></p><details><summary>Frozen assessment and intent</summary><pre>'+dump(item['intent'])+'</pre></details>'
                if draft: body+='<details><summary>Persisted draft response</summary><pre>'+dump(draft)+'</pre></details>'
                if item.get('cancelled'): body+='<h3>Persisted cancellation response</h3><pre>'+dump(item['cancelled'])+'</pre>'
                if outcome: body+='<h3>Persisted submission response</h3><pre>'+dump(outcome)+'</pre><p>See current database state below; historical responses are not refreshed after approval.</p>'
                elif not item.get('cancelled'): body+=self.form('/execute',csrf,'<input type="hidden" name="id" value="'+esc(key)+'">'+field('confirm','Type SANDBOX to confirm create + submit / resume',extra='required autocomplete="off"'),'Execute or reconcile original intent')
                if not item.get('cancelled') and draft and (not outcome or outcome.get('status')=='PENDING_APPROVAL'):
                    body+=self.form('/cancel',csrf,'<input type="hidden" name="id" value="'+esc(key)+'">'+field('confirm','Type CANCEL to cancel eligible draft / pending PO',extra='required autocomplete="off"'),'Cancel eligible requisition','danger')
                body+='</section>'
            data=b.snapshot()
            for key in ('budget','requisitions','orders','approvals','authority','risk','grants'): body+='<section><h2>'+esc(key.title())+'</h2>'+table(data[key])+'</section>'
            return self.page('Manual purchasing lab',note+body,csrf)
        if path=='/approvals':
            human=select('username','Disposable human identity',[(x['username'],x['label']) for x in b.human_options()])+field('password','Temporary Keycloak password',kind='password',extra='required autocomplete="current-password"')
            body='<div class="notice">Use the distinct temporary human credentials printed in the launcher terminal. Each inbox query and decision obtains a genuine human JWT. This disposable client uses the password grant only in this lab.</div><section><h2>Human role-filtered inbox</h2>'+self.form('/inbox',csrf,human,'Load my pending approvals')+'</section><section><h2>Approval decision</h2>'+self.form('/decision',csrf,human+field('request_id','Approval request ID',kind='number',extra='required min="1"')+select('action','Decision',[('APPROVE','Approve'),('REJECT','Reject'),('ESCALATE','Escalate')])+field('comment','Business review comment','Reviewed synthetic procurement evidence',extra='required maxlength="500"')+field('key','Idempotency key (reuse unchanged after uncertain outcome)','vote-'+secrets.token_hex(16),extra='required maxlength="80"')+field('confirm','Type SANDBOX to confirm this decision',extra='required autocomplete="off"'),'Record human decision')+'</section><section><h2>Current approval requests · sandbox admin read view</h2>'+table(b.snapshot()['approvals'])+'</section>'
            return self.page('Human approval workflow',note+body,csrf)
        if path=='/evidence':
            data=b.snapshot(); body=''
            for name in ('audit','evaluations','votes','issuance','notifications'): body+='<section><h2>'+esc(name.title())+'</h2>'+table(data[name])+'</section>'
            return self.page('Audit and execution evidence',note+body,csrf)
        raise ValueError('Unknown page')

    def handler(self):
        app=self
        class Handler(BaseHTTPRequestHandler):
            timeout=10
            def log_message(self,*args): pass # Never log URLs, credentials or submitted payloads.
            def reply(self,status,body='',cookie=None,location=None):
                encoded=body.encode('utf-8'); self.send_response(status)
                self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Content-Length',str(len(encoded)))
                self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','same-origin'); self.send_header('X-Frame-Options','DENY')
                self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
                if cookie: self.send_header('Set-Cookie',cookie)
                if location: self.send_header('Location',location)
                self.end_headers(); self.wfile.write(encoded)
            def session(self):
                c=SimpleCookie()
                try: c.load(self.headers.get('Cookie','')); sid=c['rs114'].value
                except (KeyError,ValueError): return None,None
                row=app.sessions.get(sid)
                if not row or row[1]<time.monotonic(): app.sessions.pop(sid,None); return None,None
                return sid,row[0]
            def host_ok(self): return self.headers.get('Host')==app.origin.removeprefix('http://')
            def do_GET(self):
                if not self.host_ok(): return self.reply(403,'Invalid host')
                path=urlsplit(self.path).path; sid,csrf=self.session()
                if not csrf:
                    return self.reply(200,app.page('Operator sign in','<section><p>Enter the local operator password printed in the launcher terminal.</p>'+app.form('/login','',field('password','Operator password',kind='password',extra='required autocomplete="current-password"'),'Sign in')+'</section>'))
                if path not in ('/','/employees','/assessment','/purchase','/approvals','/evidence','/simple','/simple/approvals','/simple/activity','/simple/assessment'): return self.reply(404,'Not found')
                try: self.reply(200,app.render(path,csrf))
                except Exception as e: self.reply(503,app.page('Service unavailable','<p class="notice error">'+esc(type(e).__name__+': service request could not be completed')+'</p>',csrf))
            def do_POST(self):
                if not self.host_ok() or self.headers.get('Origin')!=app.origin: return self.reply(403,'Invalid request origin')
                try:
                    if self.headers.get_content_type()!='application/x-www-form-urlencoded': raise ValueError()
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=16384: raise ValueError()
                    values=parse_qs(self.rfile.read(length).decode('utf-8'),keep_blank_values=True,max_num_fields=20,strict_parsing=True)
                    if any(len(v)!=1 for v in values.values()): raise ValueError()
                    f={k:v[0] for k,v in values.items()}
                except (ValueError,UnicodeError): return self.reply(400,'Invalid form')
                path=urlsplit(self.path).path
                if path=='/login':
                    if not hmac.compare_digest(f.get('password','').encode(),app.password.encode()):
                        time.sleep(.5); return self.reply(403,app.page('Sign in failed','<p>Invalid operator password. <a href="/">Try again</a>.</p>'))
                    sid=secrets.token_urlsafe(32); csrf=secrets.token_urlsafe(32); app.sessions.clear(); app.sessions[sid]=(csrf,time.monotonic()+8*3600)
                    return self.reply(303,cookie=f'rs114={sid}; Path=/; HttpOnly; SameSite=Strict; Max-Age=28800',location='/simple')
                sid,csrf=self.session()
                if not csrf or not hmac.compare_digest(f.get('csrf','').encode(),csrf.encode()): return self.reply(403,'Authentication or CSRF validation failed')
                if path=='/logout':
                    app.sessions.pop(sid,None); return self.reply(303,cookie='rs114=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0',location='/')
                target={'/assessment':'/assessment','/preview':'/purchase','/execute':'/purchase','/cancel':'/purchase','/inbox':'/approvals','/decision':'/approvals','/simple/run':'/simple','/simple/identity':'/simple/approvals','/simple/vote':'/simple/approvals','/simple/live':'/simple/assessment'}.get(path)
                if not target: return self.reply(404,'Not found')
                try:
                    result=app.dispatch(path,f) if path.startswith('/simple/') else app.backend.action(path,f)
                    self.reply(200,app.render(target,csrf,result=result))
                except Exception as e:
                    # Do not echo arbitrary exception text from authentication or network libraries.
                    msg=('Operation not confirmed. Review the current state and retry the original action if needed.' if path.startswith('/simple/') else (str(e)[:1500] if isinstance(e,(ValueError,RuntimeError)) else type(e).__name__))
                    try: self.reply(400,app.render(target,csrf,error=msg))
                    except Exception: self.reply(503,app.page('Operation not confirmed','<p>Inspect persisted evidence and reconcile the original command. Do not create a replacement intent.</p>',csrf))
        return Handler

    def serve(self,port=0):
        with HTTPServer(('127.0.0.1',port),self.handler()) as server:
            self.origin='http://127.0.0.1:'+str(server.server_port)
            print('\n========== STEP 117 SIMPLE + ADVANCED CONSOLE ==========',flush=True)
            print('Open:',self.origin+'/simple',flush=True); print('Local operator password:',self.password,flush=True)
            print('Ctrl+C closes the console and removes temporary resources.',flush=True)
            try: server.serve_forever(poll_interval=.5)
            except KeyboardInterrupt: print('\nClosing manual console...',flush=True)
