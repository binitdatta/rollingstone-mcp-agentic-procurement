import unittest, tempfile, json, threading, http.client, re
from pathlib import Path
from http.server import HTTPServer
from urllib.parse import urlencode
from employee_console_backend import Backend,QUERIES
from simple_employee_console import SimpleConsole,unit_price

class Fixture:
    def __init__(self,root):
        self.orders=[]; self.approvals=[]; self.votes=[]; self.calls=[]; self.hcalls=[]; self.fail=False; self.unknown=False
        self.humans=[{'username':'test-human-'+str(i),'password':'SECRET-PASSWORD-'+str(i),'subject':'subject-'+str(i),'roles':{'procurement.manager.approve'}} for i in range(3)]
        self.b=Backend(root,self.read,self.call,self.human,self.humans,lambda:{},lambda *args:{'report':{'productSku':args[1],'warehouseCode':args[0],'conservativeRoundedQty':356,'flags':['OVERDUE_PO'],'decision':'REVIEW_REQUIRED'}})
    def read(self,query):
        name=next(k for k,v in QUERIES.items() if v==query)
        reserved=sum(int(x['amount']) for x in self.orders if x['status']=='PENDING_APPROVAL'); committed=sum(int(x['amount']) for x in self.orders if x['status']=='ISSUED')
        data={'budget':[{'available':str(3000-reserved-committed),'reserved':str(reserved),'committed':str(committed),'currency':'USD'}],'orders':self.orders,'approvals':self.approvals,'votes':self.votes,'risk':[{'offer':'TEST109-C','risk':'BLOCK'}]}.get(name,[])
        return '\n'.join(json.dumps(x) for x in data)
    def call(self,name,args):
        self.calls.append((name,args.copy()))
        if name=='create_purchase_requisition': return {'success':True,'data':{'status':'DRAFT','authorization':'NOT_AUTHORIZED','requisitionNumber':'PR-'+args['offer_code'][-1]}}
        case=args['requisition_number'][-1]
        if case=='C':
            if self.unknown: raise TimeoutError('lost')
            return {'success':False,'errorCode':'PROCUREMENT_HTTP_409'}
        status='ISSUED' if case=='A' else 'PENDING_APPROVAL'; amount=600 if case=='A' else 800
        if not any(x['number']=='PO-'+case for x in self.orders): self.orders.append({'number':'PO-'+case,'status':status,'quantity':amount//10,'amount':str(amount)})
        if case=='B' and not self.approvals: self.approvals.append({'id':1,'po':'PO-B','status':'PENDING','amount':'800','effectiveRole':'procurement.manager.approve','requiredVotes':2,'votes':0})
        return {'success':True,'data':{'status':status,'authorization':'AUTONOMOUS_ISSUED' if case=='A' else 'NOT_AUTHORIZED','requisitionNumber':args['requisition_number'],'poNumber':'PO-'+case,'approvalRequestId':1 if case=='B' else None,'doaEvidence':{'policy':{'autonomous_qty':100,'autonomous_amount':'2500'}}}}
    def human(self,h,password,method,path,key,data):
        assert password==h['password']; self.hcalls.append((h['username'],method,path,key,data))
        if method=='GET': return [{'id':1,'po_number':'PO-B','warehouse_code':'TEST109-DC','currency':'USD','amount_snapshot':800,'effectiveRole':'procurement.manager.approve','required_approvals_snapshot':2,'approvalsReceived':self.approvals[0]['votes']}] if self.approvals and self.approvals[0]['status']=='PENDING' else []
        if self.fail: raise TimeoutError('lost vote')
        self.votes.append({'actor':h['subject'],'approvalId':1}); self.approvals[0]['votes']+=1
        if data['action']=='REJECT': self.approvals[0]['status']='REJECTED';self.orders[1]['status']='CANCELLED'
        elif self.approvals[0]['votes']==2: self.approvals[0]['status']='APPROVED';self.orders[1]['status']='ISSUED'
        return {'status':self.orders[1]['status'],'approvalsReceived':self.approvals[0]['votes'],'requiredApprovals':2}

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.f=Fixture(Path(self.tmp.name));self.app=SimpleConsole(self.f.b,'operator-test')
    def tearDown(self):self.f.b.close();self.tmp.cleanup()
    def vote(self,action='APPROVE',identity='0',comment='reviewed',rid='1'):return self.app.vote({'identity':identity,'request_id':rid,'action':action,'comment':comment})
    def test_workflow_and_replay(self):
        self.app.run_lab();self.assertEqual(len(self.f.calls),6);self.assertEqual(self.app.case_states(),{'C':'BLOCKED'});self.app.run_lab();self.assertEqual(len(self.f.calls),6)
        self.assertEqual(self.f.b.rows('budget')[0]['reserved'],'800');self.vote();self.vote();self.assertEqual(len(self.f.votes),1);self.app.dispatch('/simple/identity',{'identity':'1'});self.vote(identity='1');self.assertEqual(self.f.b.rows('budget')[0]['committed'],'1400');self.assertEqual(self.f.b.rows('budget')[0]['available'],'1600')
    def test_uncertain_purchase_not_blocked(self):
        self.f.unknown=True
        with self.assertRaises(TimeoutError):self.app.run_lab()
        self.assertEqual(self.app.case_states(),{});self.f.unknown=False;self.app.run_lab();self.assertEqual(self.app.case_states(),{'C':'BLOCKED'})
    def test_empty_inbox(self): self.assertIn('No pending approvals',self.app.render('/simple/approvals','csrf'))
    def test_cards_and_no_credentials(self):
        self.app.run_lab();page=self.app.render('/simple/approvals','csrf');self.assertIn('$800.00',page);self.assertIn('$10.00',page);self.assertIn('0 of 2',page);self.assertIn('Approve',page);self.assertNotIn('SECRET-PASSWORD',page);self.assertNotIn('name="password"',page);self.assertNotIn('name="key"',page);self.assertNotIn('type="number"',page)
    def test_stale_identity(self):
        self.app.run_lab();self.app.dispatch('/simple/identity',{'identity':'1'})
        with self.assertRaises(ValueError):self.vote()
        self.assertEqual(self.f.votes,[])
    def test_unknown_request(self):
        with self.assertRaises(ValueError):self.vote(rid='2')
    def test_uncertain_vote_reuses_key(self):
        self.app.run_lab();self.f.fail=True
        with self.assertRaises(TimeoutError):self.vote()
        self.assertIn('awaiting reconciliation',self.app.render('/simple/approvals','csrf'))
        with self.assertRaises(ValueError):self.vote(comment='different')
        self.f.fail=False;self.vote();posts=[x for x in self.f.hcalls if x[1]=='POST'];self.assertEqual(posts[0],posts[1])
    def test_reject(self):self.app.run_lab();self.vote(action='REJECT');self.assertEqual(self.f.b.rows('budget')[0]['reserved'],'0')
    def test_classic_routes(self):
        self.assertIn('Manual purchasing lab',self.app.render('/purchase','csrf'));self.assertIn('Approval request ID',self.app.render('/approvals','csrf'))
    def test_live_read_only(self):
        result=self.app.dispatch('/simple/live',{'warehouse':'DC-ATL','sku':'SKU-10003','currency':'USD'});self.assertIn('356',self.app.render('/simple/assessment','csrf',result));self.assertEqual(self.f.calls,[])
    def test_unit_price_decimal(self):self.assertEqual(unit_price('800','80.000','USD'),'$10.00')
    def test_actual_http(self):
        # SQLite connections must remain on their creating thread; service in test main thread via one request per helper thread.
        with HTTPServer(('127.0.0.1',0),self.app.handler()) as server:
            self.app.origin='http://127.0.0.1:'+str(server.server_port)
            def req(method,path,form=None,cookie=None,origin=None):
                result=[]
                def send():
                    c=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5); headers={}
                    if form is not None:headers.update({'Origin':origin or self.app.origin,'Content-Type':'application/x-www-form-urlencoded'})
                    if cookie:headers['Cookie']=cookie
                    c.request(method,path,urlencode(form) if form is not None else None,headers);r=c.getresponse();result.append((r.status,dict(r.getheaders()),r.read().decode()));c.close()
                t=threading.Thread(target=send);t.start();server.handle_request();t.join();return result[0]
            self.assertEqual(req('POST','/simple/run',{'csrf':'x'})[0],403)
            status,h,_=req('POST','/login',{'password':'operator-test'});self.assertEqual(status,303);self.assertEqual(h['Location'],'/simple');cookie=h['Set-Cookie'].split(';')[0]
            status,h,body=req('GET','/simple',cookie=cookie);self.assertEqual(status,200);csrf=re.search('name="csrf" value="([^\"]+)"',body)[1]
            self.assertEqual(req('POST','/simple/run',{'csrf':csrf},cookie,'http://evil.example')[0],403)
            self.assertEqual(req('POST','/simple/run',{'csrf':'bad'},cookie)[0],403)
            self.assertEqual(self.f.calls,[])
            status,_,body=req('POST','/simple/run',{'csrf':csrf},cookie);self.assertEqual(status,200);self.assertIn('Blocked',body)
            status,_,body=req('GET','/simple/approvals',cookie=cookie);self.assertEqual(status,200);self.assertIn('0 of 2',body)
            status,_,body=req('POST','/simple/vote',{'csrf':csrf,'identity':'0','request_id':'1','action':'APPROVE','comment':'reviewed'},cookie);self.assertEqual(status,200);self.assertIn('1 of 2',body)
            self.assertEqual(req('GET','/purchase',cookie=cookie)[0],200)

if __name__=='__main__':unittest.main()
