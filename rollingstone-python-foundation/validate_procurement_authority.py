#!/usr/bin/env python3
"""Isolated Step 111 acceptance: real Java, MySQL and Keycloak; no writes to procurement_db.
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
        headers['X-Correlation-ID']='step111-'+key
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
    def draft(offer,qty,key,who=writer):
        return expected(api('POST',BASE_PATH,who,key,{'offerCode':offer,'quantity':qty,
            'requiredBy':(dt.datetime.now(dt.timezone.utc).date()+dt.timedelta(days=7)).isoformat(),
            'justification':'Step 111 isolated acceptance','decisionReference':'STEP111-'+key}),200,'Draft '+key)['requisitionNumber']
    def transition(number,verb,key,who=writer):
        return api('POST',BASE_PATH+'/'+number+'/'+verb,who,key)
    def count(table,where='1=1'):
        return int(sql('SELECT COUNT(*) FROM '+table+' WHERE '+where))
    def available():
        return Decimal(sql('SELECT available_amount FROM v_procurement_budget_availability'))
    def cancel(number,key,who=writer):
        expected(transition(number,'cancel',key,who),200,'Cancel '+key)
    def submit(number,key,who=writer):
        return expected(transition(number,'submit',key,who),200,'Submit '+key)
    def policy(who,version=1,uom='EA',executive=0):
        subject=who['subject']
        require(re.fullmatch(r'[A-Za-z0-9._:-]{1,150}',subject) is not None,'Unsafe subject identifier')
        sql(f"""INSERT INTO procurement_doa_policy(actor_subject,policy_version,currency,uom,autonomous_qty,autonomous_amount,manager_qty,manager_amount,director_qty,director_amount,executive_allowed,effective_from,enabled,approved_by,evidence_ref)
                VALUES ('{subject}',{version},'USD','{uom}',100,2500,500,10000,2000,50000,{executive},UTC_DATE()-INTERVAL 1 DAY,TRUE,'synthetic-admin','STEP111-POLICY')""")
    def risk(offer,value,expired=False):
        require(offer in ('TEST109-A','TEST109-B','TEST109-C') and value in ('CLEAR','REVIEW','HIGH','BLOCK'),'Unexpected fixture')
        expiry='UTC_TIMESTAMP(6)-INTERVAL 1 DAY' if expired else 'UTC_TIMESTAMP(6)+INTERVAL 1 DAY'
        sql(f"""INSERT INTO procurement_doa_risk(offer_code,offer_version,risk,valid_until,reviewed_by,evidence_ref)
                SELECT offer_code,version,'{value}',{expiry},'synthetic-reviewer','STEP111-RISK' FROM procurement_sourcing_offer WHERE offer_code='{offer}'
                ON DUPLICATE KEY UPDATE offer_version=VALUES(offer_version),risk=VALUES(risk),valid_until=VALUES(valid_until)""")
    def denied(number,key,who=writer):
        before=(count('purchase_order'),count('approval_request'),count('procurement_doa_evaluation'),count('procurement_command'),available())
        expected(transition(number,'submit',key,who),409,'Fail-closed '+key)
        check(before==(count('purchase_order'),count('approval_request'),count('procurement_doa_evaluation'),count('procurement_command'),available()),'No side effects: '+key)
    for who in (writer,second,reader,outsider): refresh(who)
    sql('UPDATE procurement_budget SET allocated_amount=2000')
    check(available()==Decimal('2000.00'),'Synthetic budget exactly $2000')
    expected(api('GET','/api/v1/purchase-orders',reader),200,'Read API preserved')
    a=draft('TEST109-A',60,'a')
    expected(transition(a,'submit','anon',None),401,'Anonymous submit')
    expected(transition(a,'submit','reader',reader),403,'Reader submit')
    expected(transition(a,'submit','outsider',outsider),403,'Unallowlisted submit')
    expected(transition(a,'submit','other-owner',second),404,'Other actor submit')
    check(True,'Authentication, scope, allowlist and owner preserved')
    denied(a,'missing-policy')
    policy(writer)
    for offer in ('TEST109-A','TEST109-B','TEST109-C'): risk(offer,'CLEAR')
    b=draft('TEST109-B',60,'b')
    with cf.ThreadPoolExecutor(max_workers=2) as pool:
        fa=pool.submit(submit,a,'sa'); fb=pool.submit(submit,b,'sb'); ra,rb=fa.result(),fb.result()
    results=[ra,rb]
    check(sorted(x['doaEvidence']['aggregateQuantity'] for x in results)==[60,120] and sorted(x['doaDecision'] for x in results)==['AUTONOMOUS_ELIGIBLE','HUMAN_APPROVAL'],'Concurrent cross-SKU split serialized; second submission escalates')
    check({x['requiredRole'] for x in results}=={'procurement.approve','procurement.manager.approve'} and all(x['authorization']=='NOT_AUTHORIZED' and x['status']=='PENDING_APPROVAL' for x in results),'Autonomous eligibility never issues or approves; correct approval role snapshots')
    check(available()==Decimal('800.00') and count('procurement_doa_evaluation')==2,'Two atomic reservations with two authority records')
    check(submit(a,'sa')==ra and count('procurement_doa_evaluation')==2 and available()==Decimal('800.00'),'Replay does not consume authority or funds twice')
    cancel(a,'ca');cancel(b,'cb')
    check(available()==Decimal('2000.00'),'Cancellation releases budget')
    c=draft('TEST109-C',10,'c')
    rc=submit(c,'sc')
    check(rc['doaEvidence']['priorQuantity']==120 and rc['requiredRole']=='procurement.manager.approve','Cancellation does not reset rolling 24-hour exposure')
    cancel(c,'cc')
    # Policy ambiguity must fail closed; retire old version rather than changing history.
    policy(writer,2)
    a=draft('TEST109-A',10,'ambiguous')
    denied(a,'ambiguous-policy')
    sql("UPDATE procurement_doa_policy SET enabled=0 WHERE actor_subject='"+writer['subject']+"' AND policy_version=1")
    risk('TEST109-A','BLOCK')
    denied(a,'blocked-risk')
    risk('TEST109-A','HIGH',expired=True)
    high=submit(a,'high-risk')
    check(high['requiredRole']=='procurement.director.approve' and high['doaEvidence']['policy']['policy_version']=='2','High risk escalates even if stale; new policy version snapshotted')
    cancel(a,'high-cancel')
    policy(second)
    risk('TEST109-B','CLEAR',expired=True)
    b=draft('TEST109-B',10,'stale',second)
    stale=submit(b,'stale-submit',second)
    check(stale['requiredRole']=='procurement.manager.approve' and stale['doaEvidence']['riskEvidence']['status']=='MISSING_OR_STALE','Stale clear risk fails to human review')
    cancel(b,'stale-cancel',second)
    sql("DELETE FROM procurement_doa_risk WHERE offer_code='TEST109-B'")
    b=draft('TEST109-B',10,'missing-risk',second)
    missing=submit(b,'missing-risk-submit',second)
    check(missing['requiredRole']=='procurement.manager.approve','Missing risk evidence requires human review')
    cancel(b,'missing-risk-cancel',second)
    # An existing approval policy can be stricter, never weakened by DOA.
    sql("UPDATE approval_policy SET required_role='procurement.executive.approve',required_approvals=2 WHERE policy_code='TEST109-POLICY'")
    risk('TEST109-C','CLEAR')
    c=draft('TEST109-C',10,'floor',second)
    floor=submit(c,'floor-submit',second)
    check(floor['requiredRole']=='procurement.executive.approve' and floor['requiredApprovals']==2,'Existing stricter approval role and quorum preserved')
    cancel(c,'floor-cancel',second)
    sql("UPDATE approval_policy SET required_role='procurement.approve',required_approvals=1 WHERE policy_code='TEST109-POLICY'")
    # UOM mismatch with active policy denied; no transaction authorized.
    sql("UPDATE procurement_doa_policy SET enabled=0 WHERE actor_subject='"+second['subject']+"'")
    policy(second,2,uom='BOX')
    b=draft('TEST109-B',10,'bad-uom',second)
    denied(b,'uom-mismatch',second)
    cancel(b,'bad-uom-cancel',second)
    # Existing exposure older than 24h but still open is counted. Change synthetic PO history only.
    sql("UPDATE purchase_order SET created_at=UTC_TIMESTAMP(6)-INTERVAL 2 DAY,status='PENDING_APPROVAL' WHERE po_number='"+ra['poNumber']+"'")
    # Choose another SKU to avoid duplicate guard; cancelled recent submissions also still counted.
    risk('TEST109-C','CLEAR')
    c=draft('TEST109-C',10,'older-open')
    older=submit(c,'older-open-submit')
    check(older['doaEvidence']['priorQuantity']==140,'Older open exposure retained alongside recent cancelled exposure')
    cancel(c,'older-open-cancel')
    sql("UPDATE purchase_order SET status='CANCELLED' WHERE po_number='"+ra['poNumber']+"'")
    # Tighten a new policy version, preserving previous snapshots. Existing cumulative
    # exposure now exceeds even director limits, and executive routing is disabled.
    sql("UPDATE procurement_doa_policy SET enabled=0 WHERE actor_subject='"+writer['subject']+"'")
    policy(writer,3)
    sql("UPDATE procurement_doa_policy SET manager_qty=120,director_qty=130 WHERE actor_subject='"+writer['subject']+"' AND policy_version=3")
    a=draft('TEST109-A',60,'executive-disabled')
    denied(a,'executive-disabled')
    sql("UPDATE procurement_doa_policy SET effective_from=UTC_DATE()-INTERVAL 2 DAY,effective_to=UTC_DATE()-INTERVAL 1 DAY WHERE actor_subject='"+writer['subject']+"' AND policy_version=3")
    denied(a,'expired-policy')
    cancel(a,'executive-disabled-cancel')
    # Direct SQL mutation is deliberately forbidden to the application account.
    for statement in ('UPDATE procurement_doa_policy SET autonomous_qty=999',"UPDATE procurement_doa_risk SET risk='CLEAR'",'DELETE FROM procurement_doa_evaluation','UPDATE procurement_doa_evaluation SET policy_version=99'):
        app_sql(statement,expect_denied=True)
    check(True,'Restricted database account cannot rewrite policy, risk or evaluation evidence')
    check(available()==Decimal('2000.00') and count('purchase_order',"status<>'CANCELLED'")==0 and count('approval_request',"status<>'CANCELLED'")==0,'All reservations released; zero approved or issued orders')
    check(count('procurement_doa_evaluation')==count('purchase_order') and count('procurement_doa_evaluation e JOIN purchase_order p ON p.id=e.purchase_order_id',"e.correlation_id=p.correlation_id")==count('purchase_order'),'Every committed PO has correlated authority evidence')
    return {'syntheticBudgetInitial':'2000.00','syntheticBudgetFinal':str(available()),'authorityEvaluations':count('procurement_doa_evaluation'),'purchaseOrders':count('purchase_order'),'issuedPurchaseOrders':0}

def main():
    suffix=secrets.token_hex(5)
    db='procurement_step111_test_'+suffix
    app='p111_'+suffix
    account="'"+app+"'@'localhost'"
    app_password=secrets.token_urlsafe(32)+'aA9!'
    root_password=getpass.getpass('MySQL root password (isolated test database only): ')
    admin_name=input('Keycloak admin [admin]: ').strip() or 'admin'
    admin_password=getpass.getpass('Keycloak admin password (temporary test clients only): ')
    out=Path.home()/'.rollingstone'/'step111'/suffix
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    print('Acceptance evidence directory:',out,flush=True)
    proc=None; log=None; created=[]; db_created=False; user_created=False; result=None; cleanup_errors=[]
    failure=None
    with tempfile.TemporaryDirectory(prefix='rollingstone111-') as work:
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
            writer=provision('step111-test-writer-'+suffix,WRITER_ROLES,created)
            second=provision('step111-test-owner-'+suffix,WRITER_ROLES,created)
            reader=provision('step111-test-reader-'+suffix,{'procurement.read'},created)
            outsider=provision('step111-test-outsider-'+suffix,WRITER_ROLES,created)
            check(True,'Four isolated Keycloak clients have exact audience and role scopes')
            root_sql('CREATE DATABASE `'+db+'` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;');db_created=True
            root_sql("CREATE USER "+account+" IDENTIFIED BY '"+app_password+"';");user_created=True
            sql((PACKAGE/'acceptance-base.sql').read_text())
            sql((PACKAGE/'migration.sql').read_text())
            sql((PACKAGE/'permissions.template.sql').read_text().replace('__DB__',db).replace('__ACCOUNT__',account))
            sql((PACKAGE/'acceptance-fixture.sql').read_text())
            sql((DOA/'migration.sql').read_text())
            sql((DOA/'permissions.template.sql').read_text().replace('__DB__',db).replace('__ACCOUNT__',account))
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
                                   '--rollingstone.procurement.doa.enabled=true','--management.tracing.enabled=false'],env=env,stdout=log,stderr=subprocess.STDOUT)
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
            (out/'authority-evidence.json').write_text(json.dumps(json.loads(sql("SELECT JSON_ARRAYAGG(JSON_OBJECT('po',purchase_order_id,'actor',actor_subject,'policyVersion',policy_version,'decision',decision,'role',required_role,'correlationId',correlation_id,'evidence',evidence)) FROM procurement_doa_evaluation")),indent=2)+'\n')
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
            raise SystemExit('FAIL: Step 111 acceptance; see '+str(out/'acceptance.json'))
    print('PASS: STEP 111 DELEGATION OF AUTHORITY ACCEPTANCE (isolated synthetic data; no live purchasing)',flush=True)
    print('Existing services and Alex remain unchanged. Evidence:',out,flush=True)

if __name__=='__main__': main()
