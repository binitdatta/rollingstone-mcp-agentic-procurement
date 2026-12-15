#!/usr/bin/env python3
"""Isolated Step 112 acceptance: real Java, MySQL and Keycloak; no writes to procurement_db.
Run from the existing Python venv. All temporary resources are uniquely named and removed.
"""
import concurrent.futures as cf
import datetime as dt
import getpass
import json
import os
from pathlib import Path
import secrets
import re
import shutil
import socket
import subprocess
import tempfile
import time
from decimal import Decimal
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import HTTPError, URLError

import provision_inventory_iam as k

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / 'step109-procurement'
DOA = ROOT / 'step111-doa'
APPROVAL = ROOT / 'step112-approval'
JAVA = ROOT / 'rollingstone-spring-foundation'
OPENER = build_opener(ProxyHandler({}))
BASE_PATH = '/api/v1/procurement/transactions/requisitions'
AUD = 'procurement-api'
WRITER_ROLES = {'procurement.draft', 'procurement.submit'}
PASSED = []


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check(condition, message):
    require(condition, message)
    PASSED.append(message)
    print('PASS:', message, flush=True)


def config(path, password):
    require(not any(c in password for c in '\r\n\x00'), 'Unsupported newline in MySQL password')
    escaped = password.replace('\\', '\\\\').replace('"', '\\"')
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write('[client]\npassword="'+escaped+'"\n')


def mysql(cnf, user, sql, db=None, tcp=False, expect_denied=False, redactions=()):
    cmd = ['mysql', '--defaults-extra-file='+str(cnf), '--user='+user,
           '--host=localhost', '--batch', '--raw', '--skip-column-names']
    if tcp:
        cmd += ['--protocol=TCP', '--port=3306']
    if db:
        cmd += ['--database='+db]
    p = subprocess.run(cmd, input=sql, text=True, capture_output=True, timeout=60)
    if expect_denied:
        require(p.returncode != 0 and ('denied' in p.stderr.lower() or '1142' in p.stderr or '1143' in p.stderr),
                'Expected MySQL privilege denial')
        return ''
    if p.returncode:
        msg = p.stderr[-2000:]
        for secret in redactions:
            if secret:
                msg = msg.replace(secret, '[REDACTED]')
        raise RuntimeError('MySQL failed: '+msg)
    return p.stdout.strip()


def provision(name, roles, created):
    require(not k.client(name), 'Temporary Keycloak client collision')
    cfg = {'clientId':name, 'protocol':'openid-connect', 'enabled':True, 'publicClient':False,
           'bearerOnly':False, 'serviceAccountsEnabled':True, 'standardFlowEnabled':False,
           'implicitFlowEnabled':False, 'directAccessGrantsEnabled':False, 'fullScopeAllowed':False,
           'clientAuthenticatorType':'client-secret', 'attributes':{'access.token.lifespan':'300'}}
    k.post('/clients', cfg)
    created.append(name)
    client = k.client(name)
    p = '/clients/'+client['id']
    for kind in ('default','optional'):
        for scope in k.get(p+'/'+kind+'-client-scopes'):
            if kind != 'default' or scope['name'] != 'basic':
                k.call('DELETE',k.ROOT+p+'/'+kind+'-client-scopes/'+scope['id'])
    representations = [k.get('/roles/'+r) for r in sorted(roles)]
    for r in k.get(p+'/scope-mappings/realm'):
        if r['name'] not in roles:
            k.call('DELETE',k.ROOT+p+'/scope-mappings/realm',[r])
    k.post(p+'/scope-mappings/realm',representations)
    k.ensure_mapper(p+'/protocol-mappers/models',k.aud(AUD))
    k.ensure_mapper(p+'/protocol-mappers/models',k.mapper('step111-realm-roles','oidc-usermodel-realm-role-mapper',{
        'claim.name':'realm_access.roles','jsonType.label':'String','multivalued':'true',
        'access.token.claim':'true','id.token.claim':'false','userinfo.token.claim':'false'}))
    actor = k.get(p+'/service-account-user')
    rp = '/users/'+actor['id']+'/role-mappings'
    for r in k.get(rp+'/realm'):
        if r['name'] not in roles:
            k.call('DELETE',k.ROOT+rp+'/realm',[r])
    for mapping in k.get(rp).get('clientMappings',{}).values():
        if mapping.get('mappings'):
            k.call('DELETE',k.ROOT+rp+'/clients/'+mapping['id'],mapping['mappings'])
    k.post(rp+'/realm',representations)
    require({r['name'] for r in k.get(rp+'/realm/composite')} == roles, 'Unexpected effective realm roles')
    secret = k.get(p+'/client-secret')['value']
    token = k.token(k.REALM,{'grant_type':'client_credentials','client_id':name,'client_secret':secret})
    claims = k.claims(token)
    require(k.audiences(claims)=={AUD} and claims['azp']==name and claims['sub']==actor['id']
            and set(claims.get('realm_access',{}).get('roles',[]))==roles,'Unexpected token audience, actor or roles')
    return {'client':name,'subject':actor['id'],'token':token,'secret':secret,'roles':roles}


def refresh(identity):
    identity['token'] = k.token(k.REALM,{'grant_type':'client_credentials','client_id':identity['client'],'client_secret':identity['secret']})
    c=k.claims(identity['token'])
    require(k.audiences(c)=={AUD} and c['azp']==identity['client'] and c['sub']==identity['subject'] and
            set(c.get('realm_access',{}).get('roles',[]))==identity['roles'],'Refreshed identity mismatch')


def http(base, method, path, token=None, key=None, data=None):
    headers = {'Accept':'application/json'}
    if token:
        headers['Authorization']='Bearer '+token
    if key:
        headers['Idempotency-Key']=key
        headers['X-Correlation-ID']='step112-'+key
    body=None
    if data is not None:
        body=json.dumps(data,separators=(',',':')).encode()
        headers['Content-Type']='application/json'
    request=Request(base+path, data=body, headers=headers, method=method)
    try:
        with OPENER.open(request,timeout=25) as r:
            return r.status, json.loads(r.read(),parse_float=Decimal)
    except HTTPError as e:
        raw=e.read()
        try:
            return e.code,json.loads(raw,parse_float=Decimal)
        except (ValueError,UnicodeDecodeError):
            return e.code,{'detail':'Non-JSON response'}


def expected(result,status,context):
    actual,payload=result
    if actual!=status:
        raise RuntimeError(f'{context}: expected HTTP {status}, got {actual}; {payload}')
    return payload.get('data',payload)


def provision_humans(suffix, created, users, roles_created):
    # Direct password grant is restricted to this disposable acceptance client.
    roles={'procurement.approve','procurement.manager.approve'}
    for role in sorted(roles):
        try: k.get('/roles/'+role)
        except RuntimeError as e:
            if 'HTTP 404' not in str(e): raise
            k.post('/roles',{'name':role}); roles_created.append(role)
    name='step112-human-'+suffix
    require(not k.client(name),'Temporary human client collision')
    k.post('/clients',{'clientId':name,'protocol':'openid-connect','enabled':True,'publicClient':False,
        'serviceAccountsEnabled':False,'standardFlowEnabled':False,'implicitFlowEnabled':False,
        'directAccessGrantsEnabled':True,'fullScopeAllowed':False,'clientAuthenticatorType':'client-secret',
        'attributes':{'access.token.lifespan':'300'}})
    created.append(name); p='/clients/'+k.client(name)['id']
    for kind in ('default','optional'):
        for scope in k.get(p+'/'+kind+'-client-scopes'):
            if kind!='default' or scope['name']!='basic': k.call('DELETE',k.ROOT+p+'/'+kind+'-client-scopes/'+scope['id'])
    k.post(p+'/scope-mappings/realm',[k.get('/roles/'+r) for r in sorted(roles)])
    k.ensure_mapper(p+'/protocol-mappers/models',k.aud(AUD))
    # Explicit subject mapper: imported realms may lack the standard basic scope.
    k.ensure_mapper(p+'/protocol-mappers/models',k.mapper('step112-human-subject','oidc-sub-mapper',{'access.token.claim':'true','lightweight.claim':'true','introspection.token.claim':'true'}))
    k.ensure_mapper(p+'/protocol-mappers/models',k.mapper('step112-human-roles','oidc-usermodel-realm-role-mapper',{'claim.name':'realm_access.roles','jsonType.label':'String','multivalued':'true','access.token.claim':'true','id.token.claim':'false','userinfo.token.claim':'false'}))
    k.ensure_mapper(p+'/protocol-mappers/models',k.mapper('step112-human-name','oidc-usermodel-property-mapper',{'user.attribute':'username','claim.name':'preferred_username','jsonType.label':'String','access.token.claim':'true','id.token.claim':'false','userinfo.token.claim':'false'}))
    secret=k.get(p+'/client-secret')['value']; result=[]
    for i,role in enumerate(['procurement.approve','procurement.approve','procurement.manager.approve','procurement.approve']):
        username=f'step112-human-{i}-{suffix}'; password=secrets.token_urlsafe(32)+'aA9!'
        k.post('/users',{'username':username,'enabled':True,'emailVerified':True,'firstName':'Synthetic','lastName':'Approver','email':username+'@example.invalid','requiredActions':[],'credentials':[{'type':'password','value':password,'temporary':False}]})
        matches=[u for u in k.get('/users?username='+username+'&exact=true') if u['username']==username]
        require(len(matches)==1,'Human user not found'); subject=matches[0]['id']; users.append(subject)
        k.post('/users/'+subject+'/role-mappings/realm',[k.get('/roles/'+role)])
        identity={'client':name,'subject':subject,'secret':secret,'username':username,'password':password,'roles':{role}}
        refresh_human(identity);result.append(identity)
    return result

def refresh_human(identity):
    identity['token']=k.token(k.REALM,{'grant_type':'password','client_id':identity['client'],'client_secret':identity['secret'],'username':identity['username'],'password':identity['password']})
    c=k.claims(identity['token'])
    require(c.get('sub') == identity['subject'], 'Human JWT subject missing or mismatched; verify client subject mapper (claim names: '+', '.join(sorted(c))+')')
    require(k.audiences(c)=={AUD} and c.get('azp')==identity['client'] and c.get('preferred_username')==identity['username'] and set(c.get('realm_access',{}).get('roles',[]))==identity['roles'],'Unexpected human JWT audience, client, username or roles (claim names: '+', '.join(sorted(c))+')')

def exercise(base, writer, second, reader, outsider, humans, sql, app_sql):
    h1,h2,manager,unlisted=humans
    for h in humans: refresh_human(h)
    for who in (writer,second,reader,outsider): refresh(who)
    def api(method,path,who=writer,key=None,data=None): return http(base,method,path,who['token'] if who else None,key,data)
    def draft(offer,qty,key,who=writer):
        return expected(api('POST',BASE_PATH,who,key,{'offerCode':offer,'quantity':qty,'requiredBy':(dt.datetime.now(dt.timezone.utc).date()+dt.timedelta(days=7)).isoformat(),'justification':'Step 112 synthetic acceptance','decisionReference':'STEP112-'+key}),200,'Draft')['requisitionNumber']
    def submit(number,key,who=writer): return expected(api('POST',BASE_PATH+'/'+number+'/submit',who,key),200,'Submit')
    def vote(ar,who,key,action='APPROVE',comment='Synthetic reviewed evidence'):
        return api('POST','/api/v1/procurement/approvals/'+str(ar)+'/decision',who,key,{'action':action,'comment':comment})
    def count(table,where='1=1'): return int(sql('SELECT COUNT(*) FROM '+table+' WHERE '+where))
    def amounts(): return tuple(Decimal(x) for x in sql('SELECT available_amount,reserved_amount,committed_amount FROM v_procurement_budget_availability').split('\t'))
    def policy(who):
        subject=who['subject'];require(re.fullmatch(r'[A-Za-z0-9._:-]{1,150}',subject),'Unsafe fixture actor')
        sql(f"INSERT INTO procurement_doa_policy(actor_subject,policy_version,currency,uom,autonomous_qty,autonomous_amount,manager_qty,manager_amount,director_qty,director_amount,executive_allowed,effective_from,enabled,approved_by,evidence_ref) VALUES('{subject}',1,'USD','EA',100,2500,500,10000,2000,50000,0,UTC_DATE()-INTERVAL 1 DAY,TRUE,'synthetic-admin','STEP112')")
    sql('UPDATE procurement_budget SET allocated_amount=3000'); policy(writer);policy(second)
    sql("INSERT INTO procurement_doa_risk(offer_code,offer_version,risk,valid_until,reviewed_by,evidence_ref) SELECT offer_code,version,'CLEAR',UTC_TIMESTAMP(6)+INTERVAL 1 DAY,'synthetic-reviewer','STEP112' FROM procurement_sourcing_offer WHERE enabled=1")
    check(amounts()==(Decimal(3000),Decimal(0),Decimal(0)),'Initial budget $3000')
    a=draft('TEST109-A',80,'a'); ar=submit(a,'as')['approvalRequestId']
    check(amounts()==(Decimal(2200),Decimal(800),Decimal(0)),'Submission reserves $800; no commitment')
    expected(vote(ar,None,'anon'),401,'Anonymous');expected(vote(ar,writer,'machine'),403,'Machine');expected(vote(ar,outsider,'machine-approval-role'),403,'Machine with approval role');expected(vote(ar,reader,'read'),403,'Reader');expected(vote(ar,unlisted,'unlisted'),403,'Unlisted human');expected(vote(ar,manager,'wrong-role'),403,'Wrong role')
    check(count('approval_history')==0,'Anonymous, machine, reader, unlisted human and incorrect role denied')
    inbox=expected(api('GET','/api/v1/procurement/approvals/inbox',h1),200,'Inbox')
    check(any(int(x['id'])==ar for x in inbox),'Human role-filtered inbox contains request')
    # Deliberately substitute a submitter in the isolated fixture to exercise independent self-approval check.
    sql(f"UPDATE approval_request SET submitted_by='{h1['subject']}' WHERE id={ar}")
    expected(vote(ar,h1,'self'),403,'Self approval');sql(f"UPDATE approval_request SET submitted_by='{writer['subject']}' WHERE id={ar}")
    check(count('approval_history')==0,'Self approval denied independently of human allowlist')
    with cf.ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _: vote(ar,h1,'first'),range(2)))
    first=expected(results[0],200,'First vote');check(first==expected(results[1],200,'Replay') and first['status']=='PENDING' and count('approval_history')==1,'Concurrent identical vote is idempotent; quorum remains pending')
    expected(vote(ar,h1,'duplicate'),409,'Second vote same human');expected(vote(ar,h1,'first','REJECT'),409,'Conflicting idempotency payload');expected(vote(ar,h2,'late-escalation','ESCALATE'),409,'Escalation after vote')
    check(amounts()==(Decimal(2200),Decimal(800),Decimal(0)),'Partial quorum retains reservation; duplicate and late escalation rejected')
    final=expected(vote(ar,h2,'second'),200,'Final vote');check(final['status']=='APPROVED' and final['authorization']=='HUMAN_APPROVED_NOT_ISSUED','Distinct second human completes approval without issuance')
    check(amounts()==(Decimal(2200),Decimal(0),Decimal(800)),'Final approval moves $800 from reserved to committed exactly once')
    expected(vote(ar,h2,'new-terminal'),409,'Terminal order');expected(api('POST',BASE_PATH+'/'+a+'/cancel',writer,'cancel-approved'),409,'Cancel approved')
    b=draft('TEST109-B',60,'b'); br=submit(b,'bs')['approvalRequestId']
    check(expected(vote(br,manager,'reject','REJECT'),200,'Reject')['status']=='REJECTED' and amounts()==(Decimal(2200),Decimal(0),Decimal(800)),'Manager rejection releases $600 and preserves prior commitment')
    c=draft('TEST109-C',10,'c',second); cr=submit(c,'cs',second)['approvalRequestId']
    escalated=expected(vote(cr,h1,'escalate','ESCALATE'),200,'Escalate')
    check(escalated['requiredRole']=='procurement.manager.approve' and escalated['status']=='PENDING' and count('approval_request',f"id={cr} AND required_role_snapshot='procurement.approve'")==1,'Escalation preserves immutable original role and quorum')
    expected(vote(cr,h2,'old-role'),403,'Old role denied')
    with cf.ThreadPoolExecutor(max_workers=2) as pool:
        x=pool.submit(vote,cr,manager,'race-approve');y=pool.submit(api,'POST',BASE_PATH+'/'+c+'/cancel',second,'race-cancel')
        statuses=sorted([x.result()[0],y.result()[0]])
    check(statuses==[200,409],'Concurrent cancellation and approval: exactly one terminal transition')
    # Offer A remains approved; B may be reused after rejection. Changed sourcing must deny approval.
    d=draft('TEST109-B',10,'d',second); dr=submit(d,'ds',second)['approvalRequestId']
    # Second actor total is <=100 regardless of the previous race.
    sql(f"UPDATE procurement_doa_policy SET enabled=0 WHERE actor_subject='{second['subject']}'")
    expected(vote(dr,h1,'revoked-policy'),409,'Revoked policy');sql(f"UPDATE procurement_doa_policy SET enabled=1 WHERE actor_subject='{second['subject']}'")
    check(count('approval_history',f'approval_request_id={dr}')==0,'Revoked authority policy blocks approval without a vote')
    sql("UPDATE procurement_sourcing_offer SET version=version+1 WHERE offer_code='TEST109-B'")
    expected(vote(dr,h1,'changed-offer'),409,'Changed source');expected(api('POST',BASE_PATH+'/'+d+'/cancel',second,'cancel-d'),200,'Cancel changed source')
    check(count('approval_history',f'approval_request_id={dr}')==0,'Changed sourcing rejects approval without vote')
    for stmt in ('DELETE FROM approval_history','UPDATE approval_history SET decision_comment=\'rewrite\'','DELETE FROM procurement_approval_outbox','UPDATE procurement_approval_escalation SET next_role=\'rewrite\''):
        app_sql(stmt,expect_denied=True)
    check(True,'Approval history, escalation and outbox are append-only for application account')
    avail,reserved,committed=amounts()
    check(reserved==0 and avail+committed==3000 and committed in (Decimal(800),Decimal(900)) and count('purchase_order',"issued_at IS NOT NULL OR status='ISSUED'")==0,'Final budget reconciles; no reservation leakage and no issued orders')
    check(count('procurement_approval_outbox',"event_type='APPROVAL_REQUESTED'")==4 and count('procurement_approval_outbox',"event_type='APPROVAL_COMPLETED'")==count('purchase_order',"status='APPROVED'") and count('procurement_approval_outbox',"event_type='APPROVAL_ESCALATED'")==1,'Transactional notification outbox matches committed lifecycle events')
    check(count('approval_history h JOIN procurement_transaction_audit a ON h.correlation_id=a.correlation_id AND BINARY h.decided_by=a.actor_subject',"a.operation='HUMAN_APPROVAL'")==count('approval_history'),'Human votes link to JWT actor and correlation audit')
    return {'initialBudget':'3000.00','available':str(avail),'reserved':str(reserved),'committed':str(committed),'humanVotes':count('approval_history'),'outboxEvents':count('procurement_approval_outbox'),'approvedOrders':count('purchase_order',"status='APPROVED'"),'issuedOrders':0}

def main():
    suffix=secrets.token_hex(5)
    db='procurement_step112_test_'+suffix
    app='p112_'+suffix
    account="'"+app+"'@'localhost'"
    app_password=secrets.token_urlsafe(32)+'aA9!'
    root_password=getpass.getpass('MySQL root password (isolated test database only): ')
    admin_name=input('Keycloak admin [admin]: ').strip() or 'admin'
    admin_password=getpass.getpass('Keycloak admin password (temporary test clients only): ')
    out=Path.home()/'.rollingstone'/'step112'/suffix
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    print('Acceptance evidence directory:',out,flush=True)
    proc=None; log=None; created=[]; users=[]; roles_created=[]; db_created=False; user_created=False; result=None; cleanup_errors=[]
    failure=None
    with tempfile.TemporaryDirectory(prefix='rollingstone112-') as work:
        work=Path(work)
        root_cnf=work/'root.cnf'; app_cnf=work/'app.cnf'
        config(root_cnf,root_password);config(app_cnf,app_password)
        redact=(root_password,app_password,admin_password)
        def root_sql(sql,select_db=None):
            return mysql(root_cnf,'root',sql,db=select_db,redactions=redact)
        def sql(statement):
            require(db_created,'Temporary database not initialized')
            return root_sql(statement,db)
        def app_sql(statement,**opts):
            return mysql(app_cnf,app,statement,db=db,tcp=True,redactions=redact,**opts)
        try:
            # Build a private copy; never overwrite a JAR currently serving the running POC.
            print('Building private Java foundation copy (Maven output saved to evidence directory)...',flush=True)
            copied=work/'java'
            shutil.copytree(JAVA,copied,ignore=shutil.ignore_patterns('target','.git','.idea','*.bak','*.before-*','.env*','*.log','*.pem','*.key'))
            rules=copied/'procurement-service/src/main/java/com/rollingstone/platform/procurement/transaction/ProcurementRules.java'
            classes=work/'rules';classes.mkdir()
            subprocess.run(['javac','-d',str(classes),str(rules),str(PACKAGE/'ProcurementRulesCheck.java')],check=True)
            subprocess.run(['java','-cp',str(classes),'ProcurementRulesCheck'],check=True)
            authority=rules.with_name('AuthorityRules.java')
            subprocess.run(['javac','-d',str(classes),str(authority),str(DOA/'AuthorityRulesCheck.java')],check=True)
            subprocess.run(['java','-cp',str(classes),'AuthorityRulesCheck'],check=True)
            subprocess.run(['javac','-cp',str(classes),'-d',str(classes),str(rules.with_name('ApprovalRules.java')),str(APPROVAL/'ApprovalRulesCheck.java')],check=True)
            subprocess.run(['java','-cp',str(classes),'ApprovalRulesCheck'],check=True)
            with (out/'maven.log').open('w') as build_log:
                build=subprocess.run(['mvn','-B','-ntp','-pl','procurement-service','-am','verify'],cwd=copied,stdout=build_log,stderr=subprocess.STDOUT)
            if build.returncode:
                print('\n'.join((out/'maven.log').read_text(errors='replace').splitlines()[-45:]),flush=True)
                raise RuntimeError('Private Java build failed; see maven.log')
            check(True,'Maven compilation and existing test suite passed in private copy')
            jar=copied/'procurement-service/target/procurement-service-0.1.0-SNAPSHOT.jar'
            require(jar.is_file(),'Expected procurement executable JAR not found')
            version=root_sql('SELECT VERSION()')
            version_parts=version.split('-')[0].split('.')
            require(version_parts[0]=='8' and (int(version_parts[1])>0 or int(version_parts[2])>=22) and 'MariaDB' not in version,'Requires MySQL 8.x (8.0.22+ for FOR SHARE)')
            print('MySQL version:',version,flush=True)
            k.admin_token=k.token('master',{'grant_type':'password','client_id':'admin-cli','username':admin_name,'password':admin_password})
            require(k.client(AUD) is not None,'Existing procurement-api audience required')
            writer=provision('step112-test-writer-'+suffix,WRITER_ROLES,created)
            second=provision('step112-test-owner-'+suffix,WRITER_ROLES,created)
            reader=provision('step112-test-reader-'+suffix,{'procurement.read'},created)
            outsider=provision('step112-test-outsider-'+suffix,{'procurement.approve'},created)
            humans=provision_humans(suffix,created,users,roles_created)
            check(True,'Isolated machine and human JWTs have exact audience and role scopes')
            root_sql('CREATE DATABASE `'+db+'` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;');db_created=True
            root_sql("CREATE USER "+account+" IDENTIFIED BY '"+app_password+"';");user_created=True
            sql((PACKAGE/'acceptance-base.sql').read_text())
            sql((PACKAGE/'migration.sql').read_text())
            sql((PACKAGE/'permissions.template.sql').read_text().replace('__DB__',db).replace('__ACCOUNT__',account))
            sql((PACKAGE/'acceptance-fixture.sql').read_text())
            sql((DOA/'migration.sql').read_text())
            sql((DOA/'permissions.template.sql').read_text().replace('__DB__',db).replace('__ACCOUNT__',account))
            sql((APPROVAL/'migration.sql').read_text())
            sql((APPROVAL/'permissions.template.sql').read_text().replace('__DB__',db).replace('__ACCOUNT__',account))
            check(True,'Fresh MySQL schema, migration and restricted account created (not procurement_db)')
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            base=f'http://127.0.0.1:{port}'
            env=os.environ.copy()
            env.update({'DB_URL':f'jdbc:mysql://localhost:3306/{db}?connectionTimeZone=UTC&forceConnectionTimeZoneToSession=true',
                        'DB_USER':app,'DB_PASSWORD':app_password,'KEYCLOAK_ISSUER':f'{k.BASE}/realms/{k.REALM}', 'SERVER_PORT':str(port)})
            allowed=','.join(x['client']+'='+x['subject'] for x in (writer,second))
            log=(out/'service.log').open('w')
            proc=subprocess.Popen(['java','-jar',str(jar),'--server.address=127.0.0.1','--server.port='+str(port),
                                   '--rollingstone.procurement.transactions.enabled=true','--rollingstone.procurement.transactions.allowed-actors='+allowed,
                                   '--rollingstone.procurement.doa.enabled=true','--rollingstone.procurement.approvals.enabled=true',
                                   '--rollingstone.procurement.approvals.allowed-humans='+','.join(h['client']+'='+h['subject'] for h in humans[:3]),'--management.tracing.enabled=false'],env=env,stdout=log,stderr=subprocess.STDOUT)
            for _ in range(60):
                require(proc.poll() is None,'Isolated Java service exited; see service.log')
                try:
                    if http(base,'GET','/actuator/health')[0]==200: break
                except (URLError,TimeoutError,ConnectionError): pass
                time.sleep(1)
            else: raise RuntimeError('Isolated service did not become healthy; see service.log')
            check(True,'Independent Java procurement service healthy on loopback')
            result=exercise(base,writer,second,reader,outsider,humans,sql,app_sql)
            audit_rows=sql("SELECT JSON_ARRAYAGG(JSON_OBJECT('operation',operation,'resource',resource_ref,'actor',actor_subject,'client',authorized_client,'correlationId',correlation_id,'evidence',evidence)) FROM procurement_transaction_audit")
            (out/'audit-evidence.json').write_text(json.dumps(json.loads(audit_rows),indent=2)+'\n')
            (out/'authority-evidence.json').write_text(json.dumps(json.loads(sql("SELECT JSON_ARRAYAGG(JSON_OBJECT('po',purchase_order_id,'actor',actor_subject,'policyVersion',policy_version,'decision',decision,'role',required_role,'correlationId',correlation_id,'evidence',evidence)) FROM procurement_doa_evaluation")),indent=2)+'\n')
            (out/'approval-evidence.json').write_text(json.dumps(json.loads(sql("SELECT JSON_ARRAYAGG(JSON_OBJECT('request',approval_request_id,'decision',decision,'actor',decided_by,'correlation',correlation_id)) FROM approval_history")),indent=2)+'\n')
            (out/'outbox-evidence.json').write_text(json.dumps(json.loads(sql("SELECT JSON_ARRAYAGG(JSON_OBJECT('event',event_type,'request',approval_request_id,'correlation',correlation_id,'payload',payload)) FROM procurement_approval_outbox")),indent=2)+'\n')
            shutil.copy2(jar,out/'procurement-service.jar')
            os.chmod(out/'procurement-service.jar',0o600)
        except (Exception,KeyboardInterrupt) as exc:
            failure=exc
            if log: log.flush()
            if (out/'service.log').exists():
                print('========== ISOLATED SERVICE LOG TAIL ==========',flush=True)
                tail='\n'.join((out/'service.log').read_text(errors='replace').splitlines()[-30:])
                for secret in redact:
                    if secret: tail=tail.replace(secret,'[REDACTED]')
                print(tail,flush=True)
        finally:
            if proc and proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=15)
                except subprocess.TimeoutExpired: proc.kill();proc.wait()
            if log: log.close()
            # Only delete explicitly allocated temporary names. Never target procurement_db or existing clients.
            if user_created:
                try: root_sql('DROP USER '+account+';')
                except Exception as ex: cleanup_errors.append('Temporary MySQL account: '+str(ex))
            if db_created:
                try: root_sql('DROP DATABASE `'+db+'`;')
                except Exception as ex: cleanup_errors.append('Temporary MySQL database: '+str(ex))
            if created:
                try: k.admin_token=k.token('master',{'grant_type':'password','client_id':'admin-cli','username':admin_name,'password':admin_password})
                except Exception as ex: cleanup_errors.append('Keycloak cleanup authentication: '+str(ex))
            for uid in reversed(users):
                try: k.call('DELETE',k.ROOT+'/users/'+uid)
                except Exception as ex: cleanup_errors.append('Temporary human user: '+str(ex))
            for name in reversed(created):
                try:
                    c=k.client(name)
                    if c: k.call('DELETE',k.ROOT+'/clients/'+c['id'])
                except Exception as ex: cleanup_errors.append('Temporary Keycloak client '+name+': '+str(ex))
            for role in reversed(roles_created):
                try: k.call('DELETE',k.ROOT+'/roles/'+role)
                except Exception as ex: cleanup_errors.append('Temporary role: '+str(ex))
            if not cleanup_errors:
                print('PASS: temporary service, database, account, Keycloak clients, users and created roles cleaned up',flush=True)
            summary={'status':'PASS' if failure is None and not cleanup_errors else 'FAIL','assertions':PASSED,'result':result,
                     'temporaryDatabase':db,'temporaryClientNames':created,'temporaryHumanSubjects':users,'temporaryRolesCreated':roles_created,'cleanupErrors':cleanup_errors,
                     'error':None if failure is None else str(failure)}
            raw=json.dumps(summary,indent=2,default=str)
            for secret in redact:
                if secret: raw=raw.replace(secret,'[REDACTED]')
            (out/'acceptance.json').write_text(raw+'\n')
            print(raw,flush=True)
            if failure is not None or cleanup_errors:
                (out/'procurement-service.jar').unlink(missing_ok=True)
        if failure is not None or cleanup_errors:
            raise SystemExit('FAIL: Step 112 acceptance; see '+str(out/'acceptance.json'))
    print('PASS: STEP 112 HUMAN APPROVAL WORKFLOW ACCEPTANCE (isolated synthetic data; no live purchasing)',flush=True)
    print('Existing services and Alex remain unchanged. Evidence:',out,flush=True)

if __name__=='__main__': main()
