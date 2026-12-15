import http.client
from http.server import HTTPServer
import json
from pathlib import Path
import re
import tempfile
import threading
import unittest
from urllib.parse import urlencode
from employee_console import Console, table
from employee_console_backend import Backend, QUERIES, synthetic_report, validate_live_form

class BackendTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.calls=[]; self.votes=[]; self.fail=False
        def read_sql(q):
            self.assertIn(q,QUERIES.values())
            return '{"available":"3000.00","reserved":"0.00","committed":"0.00"}' if q==QUERIES['budget'] else ''
        def call(name,args):
            self.calls.append((name,args.copy()))
            if name=='create_purchase_requisition': return {'success':True,'data':{'status':'DRAFT','authorization':'NOT_AUTHORIZED','requisitionNumber':'PR-test'}}
            if name=='submit_purchase_requisition':
                if self.fail: raise RuntimeError('Lost response')
                return {'success':True,'data':{'status':'PENDING_APPROVAL','authorization':'NOT_AUTHORIZED','requisitionNumber':'PR-test','approvalRequestId':1}}
            return {'success':True,'data':{'status':'CANCELLED'}}
        def vote(*args): self.votes.append(args);return {'success':True}
        self.b=Backend(Path(self.tmp.name),read_sql,call,vote,[{'username':'one'},{'username':'two'}],lambda:{},lambda *x:x)
    def tearDown(self): self.b.close();self.tmp.cleanup()
    def preview(self,scenario='A'): return self.b.preview(scenario)['id']
    def execute(self,key): return self.b.action('/execute',{'id':key,'confirm':'SANDBOX'})
    def test_scenarios(self):
        for case,qty in [('A',60),('B',80),('C',10)]:
            r,o=synthetic_report(case,'3000.00');self.assertEqual(r['conservativeRoundedQty'],qty);self.assertEqual(o['offerCode'],'TEST109-'+case)
    def test_preview_no_writes_and_stable(self):
        a=self.preview(); self.assertEqual(a,self.preview());self.assertEqual(self.calls,[]);self.assertEqual(len(self.b.intents()),1)
    def test_invalid_scenario(self):
        with self.assertRaises(ValueError): self.preview('LIVE')
    def test_confirm_required(self):
        key=self.preview()
        with self.assertRaises(ValueError): self.b.action('/execute',{'id':key,'confirm':'yes'})
        self.assertEqual(self.calls,[])
    def test_unknown_key(self):
        with self.assertRaises(ValueError): self.execute('0'*64)
    def test_replay_uses_checkpoint(self):
        key=self.preview();self.assertEqual(self.execute(key),self.execute(key));self.assertEqual(len(self.calls),2)
    def test_recover_lost_submission(self):
        key=self.preview(); self.fail=True
        with self.assertRaises(RuntimeError): self.execute(key)
        self.assertIsNotNone(self.b.intents()[0]['draft']);self.fail=False;self.execute(key)
        self.assertEqual(self.calls[1],self.calls[2]);self.assertEqual(len(self.calls),3)
    def test_cancel_terminal(self):
        key=self.preview();self.execute(key);f={'id':key,'confirm':'CANCEL'}
        self.assertEqual(self.b.action('/cancel',f),self.b.action('/cancel',f));self.assertEqual(len(self.calls),3)
        with self.assertRaises(ValueError): self.execute(key)
    def test_live_form(self): self.assertEqual(self.b.action('/assessment',{'warehouse':'DC-ATL','sku':'SKU-10003','currency':'USD'}),('DC-ATL','SKU-10003','USD'))
    def test_live_injection(self):
        with self.assertRaises(ValueError): validate_live_form({'warehouse':'--help','sku':'x;ls','currency':'USD'})
    def test_human_requires_confirmation(self):
        with self.assertRaises(ValueError): self.b.action('/decision',{'username':'one','password':'test'})
        self.assertFalse(self.votes)
    def test_human_passes_exact_credentials_and_key(self):
        self.b.action('/decision',{'username':'two','password':'test-password','request_id':'1','action':'APPROVE','comment':'reviewed','key':'vote-12345678','confirm':'SANDBOX'})
        self.assertEqual(self.votes[0][0]['username'],'two');self.assertEqual(self.votes[0][1],'test-password');self.assertEqual(self.votes[0][4],'vote-12345678')
    def test_human_path_injection(self):
        with self.assertRaises(ValueError): self.b.action('/decision',{'username':'one','password':'x','request_id':'1/../2','action':'APPROVE','comment':'reviewed','key':'vote-12345678','confirm':'SANDBOX'})
    def test_snapshot_static(self): self.assertEqual(set(self.b.snapshot()),set(QUERIES))
    def test_html_escapes(self): self.assertNotIn('<script>',table([{'input':'<script>'}]))

class Fake:
    def __init__(self): self.actions=[]
    def snapshot(self): return {k:[] for k in QUERIES}
    def employees(self): return {'profile':{'name':'<script>alert(1)</script>'}}
    def intents(self): return []
    def human_options(self): return []
    def action(self,path,f): self.actions.append(path); return {'result':'<unsafe>'}

class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.fake=Fake(); self.app=Console(self.fake,'operator-test-password');self.server=HTTPServer(('127.0.0.1',0),self.app.handler());self.port=self.server.server_port;self.app.origin='http://127.0.0.1:'+str(self.port)
        self.thread=threading.Thread(target=self.server.serve_forever,kwargs={'poll_interval':.01},daemon=True);self.thread.start()
    def tearDown(self): self.server.shutdown();self.server.server_close();self.thread.join()
    def req(self,method,path,form=None,cookie=None,origin=None,host=None):
        c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=5);headers={}
        if form is not None: headers.update({'Content-Type':'application/x-www-form-urlencoded','Origin':origin or self.app.origin})
        if host: headers['Host']=host
        if cookie: headers['Cookie']=cookie
        c.request(method,path,urlencode(form) if form is not None else None,headers);r=c.getresponse();result=(r.status,dict(r.getheaders()),r.read().decode());c.close();return result
    def login(self):
        status,headers,_=self.req('POST','/login',{'password':'operator-test-password'});self.assertEqual(status,303);self.assertIn('HttpOnly',headers['Set-Cookie']);cookie=headers['Set-Cookie'].split(';')[0]
        status,_,body=self.req('GET','/',cookie=cookie);self.assertEqual(status,200);csrf=re.search('name="csrf" value="([^"]+)"',body).group(1);return cookie,csrf
    def test_unauthenticated_get(self): self.assertIn('Operator sign in',self.req('GET','/purchase')[2])
    def test_unauthenticated_write(self): self.assertEqual(self.req('POST','/execute',{'csrf':'x'})[0],403);self.assertFalse(self.fake.actions)
    def test_bad_host(self): self.assertEqual(self.req('GET','/',host='evil.example')[0],403)
    def test_cross_origin(self): self.assertEqual(self.req('POST','/login',{'password':'operator-test-password'},origin='http://evil.example')[0],403)
    def test_browser_form_referrer_policy(self):
        status,headers,body=self.req('GET','/')
        self.assertEqual(status,200)
        self.assertEqual(headers['Referrer-Policy'],'same-origin')
        self.assertIn('action="/login"',body)
        cookie,csrf=self.login()
        self.assertEqual(self.req('POST','/preview',{'csrf':csrf,'scenario':'A'},cookie)[0],200)
    def test_null_origin_rejected(self):
        self.assertEqual(self.req('POST','/login',{'password':'operator-test-password'},origin='null')[0],403)
        cookie,csrf=self.login()
        self.assertEqual(self.req('POST','/preview',{'csrf':csrf,'scenario':'A'},cookie,origin='null')[0],403)
        self.assertFalse(self.fake.actions)
    def test_wrong_password(self): self.assertEqual(self.req('POST','/login',{'password':'bad'})[0],403)
    def test_csrf(self):
        cookie,csrf=self.login();self.assertEqual(self.req('POST','/preview',{'csrf':'wrong'},cookie)[0],403);self.assertFalse(self.fake.actions)
    def test_valid_post_and_escape(self):
        cookie,csrf=self.login();status,headers,body=self.req('POST','/preview',{'csrf':csrf,'scenario':'A'},cookie);self.assertEqual(status,200);self.assertIn('&lt;unsafe&gt;',body);self.assertNotIn('<unsafe>',body);self.assertEqual(headers['Cache-Control'],'no-store');self.assertEqual(self.fake.actions,['/preview'])
    def test_logout(self):
        cookie,csrf=self.login();self.assertEqual(self.req('POST','/logout',{'csrf':csrf},cookie)[0],303);self.assertEqual(self.req('POST','/preview',{'csrf':csrf},cookie)[0],403)
    def test_all_pages(self):
        cookie,csrf=self.login()
        for p in ('/','/employees','/assessment','/purchase','/approvals','/evidence'):
            status,headers,body=self.req('GET',p,cookie=cookie);self.assertEqual(status,200,p);self.assertNotIn('<script>alert(1)</script>',body);self.assertEqual(headers['X-Frame-Options'],'DENY')

if __name__=='__main__': unittest.main()
