#!/usr/bin/env python3
"""Isolated Step 109 acceptance: real Java, MySQL and Keycloak; no writes to procurement_db.
Run from the existing Python venv. All temporary resources are uniquely named and removed.
"""
import concurrent.futures as cf
import datetime as dt
import getpass
import json
import os
from pathlib import Path
import secrets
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
    k.ensure_mapper(p+'/protocol-mappers/models',k.mapper('step109-realm-roles','oidc-usermodel-realm-role-mapper',{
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
        headers['X-Correlation-ID']='step109-'+key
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


def exercise(base, writer, second, reader, outsider, sql, app_sql):
    def api(method,path,who=writer,key=None,data=None):
        return http(base,method,path,who['token'] if who else None,key,data)
    def draft(offer,qty,key,who=writer,**extra):
        body={'offerCode':offer,'quantity':qty,'requiredBy':(dt.datetime.now(dt.timezone.utc).date()+dt.timedelta(days=7)).isoformat(),
              'justification':'Step 109 synthetic acceptance only','decisionReference':'STEP109-TEST-'+key}
        body.update(extra)
        return api('POST',BASE_PATH,who,key,body)
    def transition(number,verb,key,who=writer):
        return api('POST',BASE_PATH+'/'+number+'/'+verb,who,key)
    def scalar(query):
        return sql(query)
    def available():
        return Decimal(scalar('SELECT available_amount FROM v_procurement_budget_availability'))
    def count(table, where='1=1'):
        return int(scalar('SELECT COUNT(*) FROM '+table+' WHERE '+where))
    def status(number):
        # number is returned by our server and validated before SQL interpolation.
        require(number.startswith('PR-') and len(number)==35 and number[3:].isalnum(),'Unexpected requisition number')
        return scalar("SELECT status FROM purchase_requisition WHERE requisition_number='"+number+"'")
    def parallel(*calls):
        with cf.ThreadPoolExecutor(max_workers=len(calls)) as pool:
            futures=[pool.submit(call) for call in calls]
            return [f.result() for f in futures]
    for identity in (writer,second,reader,outsider): refresh(identity)
    check(available()==Decimal('1000.00'),'Isolated initial budget exactly $1000')
    expected(api('GET','/api/v1/purchase-orders',reader),200,'Existing read API')
    expected(api('GET','/api/v1/procurement/budgets',reader),200,'Existing budget API')
    check(True,'Existing read APIs work with read-only token')
    expected(draft('TEST109-A',60,'anonymous',None),401,'Anonymous writer')
    expected(draft('TEST109-A',60,'read-only',reader),403,'Reader writer attempt')
    expected(draft('TEST109-A',60,'non-allowlisted',outsider),403,'Role holder not allowlisted')
    check(True,'Authentication, role and client/subject allowlist enforced')
    expected(draft('TEST109-A',60,'spoof',unitPrice=0.01),400,'Client price spoof')
    expected(draft('TEST109-A',60,'actor-spoof',requestedBy='manager'),400,'Client actor spoof')
    expected(draft('TEST109-A',11,'bad-multiple'),409,'Invalid order multiple')
    expected(draft('TEST109-DISABLED',60,'disabled'),409,'Disabled offer')
    expected(draft('MISSING-OFFER',60,'missing'),409,'Unknown offer')
    check(count('purchase_requisition')==0 and count('procurement_command')==0,'Invalid requests roll back without records')
    for query in ("UPDATE procurement_sourcing_offer SET unit_price=1 WHERE offer_code='TEST109-A'",
                  "UPDATE approval_policy SET required_approvals=1",
                  "UPDATE procurement_budget SET allocated_amount=99999", "DELETE FROM procurement_transaction_audit"):
        app_sql(query,expect_denied=True)
    check(True,'Restricted database account cannot change source prices, policy, allocation or delete audit')
    aa,ab=parallel(lambda:draft('TEST109-A',60,'same-draft'),lambda:draft('TEST109-A',60,'same-draft'))
    a=expected(aa,200,'Concurrent draft A'); ar=expected(ab,200,'Concurrent draft B')
    check(a==ar and count('purchase_requisition')==1 and a['estimatedAmount']==Decimal('600.00'),'Concurrent identical draft idempotency and server price')
    an=a['requisitionNumber']
    expected(draft('TEST109-A',70,'same-draft'),409,'Different payload same key')
    expected(draft('TEST109-A',60,'distinct-key'),409,'Duplicate warehouse SKU')
    expected(transition(an,'submit','not-owner',second),404,'Other actor submit')
    check(count('purchase_requisition')==1 and available()==Decimal('1000.00'),'Idempotency conflict, active duplicate and ownership enforced')
    b=expected(draft('TEST109-B',60,'draft-b'),200,'Second SKU draft');bn=b['requisitionNumber']
    check(count('purchase_requisition')==2 and available()==Decimal('1000.00'),'Draft does not reserve budget')
    outcomes=parallel(lambda:transition(an,'submit','submit-a'),lambda:transition(bn,'submit','submit-b'))
    check(sorted(x[0] for x in outcomes)==[200,409],'Concurrent $600 submissions against $1000 budget: exactly one succeeds')
    winner_index=0 if outcomes[0][0]==200 else 1
    win,lose=(an,bn) if winner_index==0 else (bn,an)
    wk,lk=('submit-a','submit-b') if winner_index==0 else ('submit-b','submit-a')
    w=expected(outcomes[winner_index],200,'Winning submit')
    check(w['status']=='PENDING_APPROVAL' and w['authorization']=='NOT_AUTHORIZED' and w['reservedAmount']==Decimal('600.00') and w['requiredApprovals']==1,
          'Approval request created with amount and policy snapshot')
    check(status(win)=='CONVERTED' and status(lose)=='DRAFT' and available()==Decimal('400.00') and count('purchase_order')==1
          and count('approval_request',"status='PENDING'")==1,'Atomic PO, approval, budget reservation and loser rollback')
    replay=expected(transition(win,'submit',wk),200,'Submit replay')
    expected(transition(win,'submit','new-submit'),409,'Duplicate submit different key')
    check(replay==w and count('purchase_order')==1 and available()==Decimal('400.00'),'Submission replay cannot duplicate PO or reservation')
    cancelled=expected(transition(win,'cancel','cancel-winner'),200,'Cancel winning pending PO')
    check(cancelled['releasedAmount']==Decimal('600.00') and available()==Decimal('1000.00') and status(win)=='CANCELLED'
          and count('approval_request',"status='CANCELLED'")==1,'Cancellation releases reservation and closes approval atomically')
    check(expected(transition(win,'cancel','cancel-winner'),200,'Cancel replay')==cancelled,'Cancellation idempotency')
    retry=expected(transition(lose,'submit',lk),200,'Retry failed command after funds released')
    check(retry['reservedAmount']==Decimal('600.00') and available()==Decimal('400.00'),'Failed submission retry succeeds without stale idempotency row')
    expected(transition(lose,'cancel','cancel-loser'),200,'Cancel second pending PO')
    check(available()==Decimal('1000.00'),'Second reservation released')
    c=expected(draft('TEST109-C',80,'draft-changed'),200,'Draft before price change')['requisitionNumber']
    sql("UPDATE procurement_sourcing_offer SET unit_price=11,version=version+1 WHERE offer_code='TEST109-C'")
    expected(transition(c,'submit','changed-submit'),409,'Changed sourcing evidence')
    check(status(c)=='DRAFT' and available()==Decimal('1000.00') and count('purchase_order')==2,'Changed offer fails closed with full rollback')
    expected(transition(c,'cancel','cancel-changed'),200,'Cancel changed draft')
    sql("UPDATE procurement_sourcing_offer SET unit_price=10,version=version+1 WHERE offer_code='TEST109-C'")
    c2=expected(draft('TEST109-C',80,'draft-high'),200,'High value draft')['requisitionNumber']
    high=expected(transition(c2,'submit','submit-high'),200,'High-value submit')
    check(high['requiredApprovals']==2 and high['reservedAmount']==Decimal('800.00') and available()==Decimal('200.00'),
          'Higher approval policy snapshotted; still not authorized')
    expected(transition(c2,'cancel','cancel-high'),200,'Cancel high value')
    over=expected(draft('TEST109-A',110,'draft-over'),200,'Over-budget draft')['requisitionNumber']
    expected(transition(over,'submit','submit-over'),409,'Over budget submit')
    check(status(over)=='DRAFT' and available()==Decimal('1000.00'),'Budget shortfall does not reserve or create purchase order')
    expected(transition(over,'cancel','cancel-over'),200,'Cancel over-budget draft')
    ambiguous=expected(draft('TEST109-A',10,'draft-policy'),200,'Draft with policy test')['requisitionNumber']
    sql("INSERT INTO approval_policy(policy_code,currency,min_amount,max_amount,required_role,required_approvals,prohibit_self_approval,effective_from) VALUES('TEST109-AMBIGUOUS','USD',0,200,'procurement.approve',1,TRUE,UTC_DATE())")
    expected(transition(ambiguous,'submit','submit-policy'),409,'Ambiguous approval policy')
    check(status(ambiguous)=='DRAFT' and available()==Decimal('1000.00'),'Ambiguous policy fails closed; no reservation')
    expected(transition(ambiguous,'cancel','cancel-policy'),200,'Cancel policy test draft')
    check(count('purchase_order',"status<>'CANCELLED'")==0 and count('purchase_order')==3 and count('approval_history')==0
          and count('approval_request',"status<>'CANCELLED'")==0 and available()==Decimal('1000.00'),
          'No approved or issued purchase orders, no approval decisions, all reservations released')
    check(count('procurement_transaction_audit')==count('procurement_command') and count('procurement_transaction_audit')==15
          and count('purchase_order_status_history')==6 and count('procurement_requisition_source')==6,
          'Persistent idempotency, sourcing and append-only transaction audit evidence')
    check(count('procurement_transaction_audit',"actor_subject='"+writer['subject']+"'")==15 and
          count('procurement_transaction_audit',"JSON_VALID(evidence)=1 AND correlation_id LIKE 'step109-%'")==15,
          'JWT actor and correlation-linked evidence persisted for every committed command')
    return {'syntheticBudgetInitial':'1000.00','syntheticBudgetFinal':str(available()),'createdPurchaseOrders':count('purchase_order'),
            'issuedPurchaseOrders':0,'auditRecords':count('procurement_transaction_audit'),'sourceRecords':count('procurement_requisition_source')}


def main():
    suffix=secrets.token_hex(5)
    db='procurement_step109_test_'+suffix
    app='p109_'+suffix
    account="'"+app+"'@'localhost'"
    app_password=secrets.token_urlsafe(32)+'aA9!'
    root_password=getpass.getpass('MySQL root password (isolated test database only): ')
    admin_name=input('Keycloak admin [admin]: ').strip() or 'admin'
    admin_password=getpass.getpass('Keycloak admin password (temporary test clients only): ')
    out=Path.home()/'.rollingstone'/'step109'/suffix
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    print('Acceptance evidence directory:',out,flush=True)
    proc=None; log=None; created=[]; db_created=False; user_created=False; result=None; cleanup_errors=[]
    failure=None
    with tempfile.TemporaryDirectory(prefix='rollingstone109-') as work:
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
            writer=provision('step109-test-writer-'+suffix,WRITER_ROLES,created)
            second=provision('step109-test-owner-'+suffix,WRITER_ROLES,created)
            reader=provision('step109-test-reader-'+suffix,{'procurement.read'},created)
            outsider=provision('step109-test-outsider-'+suffix,WRITER_ROLES,created)
            check(True,'Four isolated Keycloak clients have exact audience and role scopes')
            root_sql('CREATE DATABASE `'+db+'` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;');db_created=True
            root_sql("CREATE USER "+account+" IDENTIFIED BY '"+app_password+"';");user_created=True
            sql((PACKAGE/'acceptance-base.sql').read_text())
            sql((PACKAGE/'migration.sql').read_text())
            sql((PACKAGE/'permissions.template.sql').read_text().replace('__DB__',db).replace('__ACCOUNT__',account))
            sql((PACKAGE/'acceptance-fixture.sql').read_text())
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
                                   '--management.tracing.enabled=false'],env=env,stdout=log,stderr=subprocess.STDOUT)
            for _ in range(60):
                require(proc.poll() is None,'Isolated Java service exited; see service.log')
                try:
                    if http(base,'GET','/actuator/health')[0]==200: break
                except (URLError,TimeoutError,ConnectionError): pass
                time.sleep(1)
            else: raise RuntimeError('Isolated service did not become healthy; see service.log')
            check(True,'Independent Java procurement service healthy on loopback')
            result=exercise(base,writer,second,reader,outsider,sql,app_sql)
            audit_rows=sql("SELECT JSON_ARRAYAGG(JSON_OBJECT('operation',operation,'resource',resource_ref,'actor',actor_subject,'client',authorized_client,'correlationId',correlation_id,'evidence',evidence)) FROM procurement_transaction_audit")
            (out/'audit-evidence.json').write_text(json.dumps(json.loads(audit_rows),indent=2)+'\n')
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
            for name in reversed(created):
                try:
                    c=k.client(name)
                    if c: k.call('DELETE',k.ROOT+'/clients/'+c['id'])
                except Exception as ex: cleanup_errors.append('Temporary Keycloak client '+name+': '+str(ex))
            if not cleanup_errors:
                print('PASS: temporary service, database, account and Keycloak clients cleaned up',flush=True)
            summary={'status':'PASS' if failure is None and not cleanup_errors else 'FAIL','assertions':PASSED,'result':result,
                     'temporaryDatabase':db,'temporaryClientNames':created,'cleanupErrors':cleanup_errors,
                     'error':None if failure is None else str(failure)}
            raw=json.dumps(summary,indent=2,default=str)
            for secret in redact:
                if secret: raw=raw.replace(secret,'[REDACTED]')
            (out/'acceptance.json').write_text(raw+'\n')
            print(raw,flush=True)
            if failure is not None or cleanup_errors:
                (out/'procurement-service.jar').unlink(missing_ok=True)
        if failure is not None or cleanup_errors:
            raise SystemExit('FAIL: Step 109 acceptance; see '+str(out/'acceptance.json'))
    print('PASS: STEP 109 TRANSACTIONAL PROCUREMENT REST ACCEPTANCE (isolated synthetic data; no live purchasing)',flush=True)
    print('Existing services and Alex remain unchanged. Evidence:',out,flush=True)

if __name__=='__main__': main()
