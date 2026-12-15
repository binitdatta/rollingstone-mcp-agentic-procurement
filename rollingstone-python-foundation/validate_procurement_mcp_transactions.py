#!/usr/bin/env python3
"""Step 110: isolated real MCP / token exchange / REST / MySQL acceptance."""
import sys
import traceback
from validate_procurement_transactions import (dt,getpass,json,os,Path,secrets,shutil,socket,subprocess,tempfile,time,Decimal,URLError,k,ROOT,PACKAGE,JAVA,AUD,PASSED,require,check,config,mysql,provision,http)

def exercise_mcp(base, writer, second, reader, drafter, outsider, exchanger, scope_name, sql, out):
    import asyncio
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    from rollingstone_common.execution_context import ActorType,create_execution_context,execution_scope,get_context_headers
    from rollingstone_http.audit_engine import HttpAuditEngine
    from rollingstone_http.audited_transport import AuditedHttpClientFactory
    from rollingstone_governance.event_publisher import create_default_audit_publisher
    from validate_procurement_mcp import EXPECTED
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    url=f'http://127.0.0.1:{port}/mcp'
    env=os.environ.copy()
    env.update({'STEP110_MCP_CLIENT_ID':exchanger['client'],'STEP110_MCP_CLIENT_SECRET':exchanger['secret'],
                'STEP110_MCP_SCOPE':scope_name,'STEP110_ALLOWED_CLIENTS':','.join(x['client'] for x in (writer,second,reader,drafter)),
                'STEP110_ISSUER':f'{k.BASE}/realms/{k.REALM}','STEP110_API_URL':base+'/api/v1','STEP110_MCP_PORT':str(port),
                'STEP110_AUDIT_DIR':str(out/'mcp-audit'),'ROLLINGSTONE_CORRELATION_HEADER':'X-Correlation-ID'})
    def token_for(who):
        token=k.token(k.REALM,{'grant_type':'client_credentials','client_id':who['client'],'client_secret':who['secret'],'scope':scope_name})
        claims=k.claims(token)
        require(k.audiences(claims)=={exchanger['client']} and claims['sub']==who['subject'] and claims['azp']==who['client'] and set(claims.get('realm_access',{}).get('roles',[]))==who['roles'] and scope_name in claims.get('scope','').split(),'MCP subject token mismatch')
        return token
    publisher=create_default_audit_publisher(audit_directory=str(out/'client-audit'),application_name='step110-client',console_enabled=False,durable_write=True,fail_on_error=True)
    factory=AuditedHttpClientFactory(HttpAuditEngine(publisher))
    log=(out/'mcp-service.log').open('w'); process=None
    try:
        process=subprocess.Popen([sys.executable,'-m','rollingstone_mcp.procurement_transaction_mcp_server'],cwd=Path(__file__).resolve().parent,env=env,stdout=log,stderr=subprocess.STDOUT)
        for _ in range(45):
            require(process.poll() is None,'MCP process exited; see mcp-service.log')
            try:
                if httpx.post(url,json={'jsonrpc':'2.0','id':1,'method':'tools/list'},headers={'Accept':'application/json, text/event-stream'},timeout=2,trust_env=False).status_code==401: break
            except httpx.TransportError: pass
            time.sleep(1)
        else: raise RuntimeError('MCP startup or anonymous rejection failed')
        check(True,'Independent MCP server healthy; anonymous HTTP 401')
        def raw_denial(token):
            return httpx.post(url,json={'jsonrpc':'2.0','id':1,'method':'tools/list'},headers={'Accept':'application/json, text/event-stream','Authorization':'Bearer '+token},timeout=10,trust_env=False).status_code
        # API audience token is valid but must not authenticate to the MCP audience.
        subject=token_for(writer)
        exchanged=k.token(k.REALM,{'grant_type':'urn:ietf:params:oauth:grant-type:token-exchange','client_id':exchanger['client'],'client_secret':exchanger['secret'],'subject_token':subject,'subject_token_type':'urn:ietf:params:oauth:token-type:access_token','requested_token_type':'urn:ietf:params:oauth:token-type:access_token','audience':'procurement-api'})
        claims=k.claims(exchanged)
        check(k.audiences(claims)=={'procurement-api'} and claims['azp']==exchanger['client'] and claims['sub']==writer['subject'] and set(claims.get('realm_access',{}).get('roles',[]))==writer['roles'],'Standard token exchange preserves subject and exact permitted roles')
        check(raw_denial(exchanged)==401,'API token rejected by MCP audience')
        check(http(base,'GET','/api/v1/purchase-orders',subject)[0]==401,'MCP subject token rejected by REST audience')
        check(raw_denial(token_for(outsider)) in (401,403),'Unallowlisted MCP client rejected')
        missing_scope=k.token(k.REALM,{'grant_type':'client_credentials','client_id':writer['client'],'client_secret':writer['secret']})
        check(scope_name not in k.claims(missing_scope).get('scope','').split() and raw_denial(missing_scope)==403,'Correct-audience token without required access scope rejected')
        for actor in (reader,drafter):
            source=token_for(actor)
            delegated=k.token(k.REALM,{'grant_type':'urn:ietf:params:oauth:grant-type:token-exchange','client_id':exchanger['client'],'client_secret':exchanger['secret'],'subject_token':source,'subject_token_type':'urn:ietf:params:oauth:token-type:access_token','requested_token_type':'urn:ietf:params:oauth:token-type:access_token','audience':'procurement-api'})
            c=k.claims(delegated)
            check(k.audiences(c)=={'procurement-api'} and c['sub']==actor['subject'] and c['azp']==exchanger['client'] and set(c.get('realm_access',{}).get('roles',[]))==actor['roles'],'Exchange cannot elevate '+actor['client'])
        async def session_call(actor,name=None,args=None,correlation=None):
            token=await asyncio.to_thread(token_for,actor)
            context=create_execution_context(actor_name='step110-acceptance',actor_type=ActorType.AI_EMPLOYEE,application_name='step110-client',correlation_id=correlation or 'step110-'+secrets.token_hex(12))
            with execution_scope(context):
                async with streamablehttp_client(url=url,headers={**get_context_headers(),'Authorization':'Bearer '+token,'Accept-Encoding':'identity'},httpx_client_factory=factory.create_mcp_http_client) as (r,w,_):
                    async with ClientSession(r,w) as session:
                        await session.initialize()
                        if name is None: return {t.name for t in (await session.list_tools()).tools}
                        result=await session.call_tool(name,arguments=args or {})
                        require(not result.isError,f'MCP protocol/tool error: {name}')
                        payload=result.structuredContent
                        require(isinstance(payload,dict),'Missing structured tool result')
                        return payload.get('result',payload)
        def call(actor,name,args,correlation=None): return asyncio.run(session_call(actor,name,args,correlation))
        create='create_purchase_requisition';submit='submit_purchase_requisition';cancel='cancel_purchase_requisition'
        check(asyncio.run(session_call(reader))==set(EXPECTED)|{create,submit,cancel},'All 16 procurement tools discovered; role checks occur at invocation')
        for name in EXPECTED:
            data=call(reader,name,{'size':1})
            require(data.get('success') is True and len(data['data']['items'])<=1,'Existing read tool failed: '+name)
        check(True,'All 13 read-only tools work through isolated MCP server')
        def draft_args(offer,qty,key): return {'offer_code':offer,'quantity':qty,'required_by':(dt.datetime.now(dt.timezone.utc).date()+dt.timedelta(days=7)).isoformat(),'justification':'Step 110 synthetic acceptance only','decision_reference':'STEP110-'+key,'idempotency_key':key}
        def trans_args(number,key): return {'requisition_number':number,'idempotency_key':key}
        def outcome(payload,status):
            require(payload.get('httpStatus')==status and payload.get('success')==(status==200),f'Expected {status}, got {payload}')
            return payload.get('data',payload)
        def available(): return Decimal(sql('SELECT available_amount FROM v_procurement_budget_availability'))
        def count(table,where='1=1'): return int(sql('SELECT COUNT(*) FROM '+table+' WHERE '+where))
        fake='PR-'+'0'*32
        for name,args in ((create,draft_args('TEST109-A',60,'reader-draft')),(submit,trans_args(fake,'reader-submit')),(cancel,trans_args(fake,'reader-cancel'))):
            require(outcome(call(reader,name,args),403)['errorCode']=='INSUFFICIENT_TOOL_ROLE','Read-only actor reached backend')
        for name in (submit,cancel): require(outcome(call(drafter,name,trans_args(fake,'draft-only-'+name)),403)['errorCode']=='INSUFFICIENT_TOOL_ROLE','Draft-only actor reached backend')
        check(count('procurement_command')==0 and count('purchase_requisition')==0,'Read-only and draft-only forbidden mutations rejected before REST')
        outcome(call(writer,create,draft_args('TEST109-A',11,'bad-multiple')),409)
        check(count('purchase_requisition')==0,'Invalid quantity fails closed through MCP')
        # Retain the draft-only actor's synthetic draft until isolated cleanup.
        # Use TEST109-C, and exclude it from competing budget case.
        d=outcome(call(drafter,create,draft_args('TEST109-C',80,'draft-only-ok')),200)
        check(d['status']=='DRAFT' and available()==Decimal('1000.00'),'Draft-only actor can create but cannot reserve')
        args=draft_args('TEST109-A',60,'same-draft')
        async def twice(): return await asyncio.gather(session_call(writer,create,args,'step110-draft-a'),session_call(writer,create,args,'step110-draft-a-replay'))
        a,b=map(lambda p:outcome(p,200),asyncio.run(twice()))
        check(a==b and Decimal(str(a['estimatedAmount']))==Decimal('600.00') and count('purchase_requisition')==2,'Concurrent identical MCP drafts idempotent; backend price authoritative')
        an=a['requisitionNumber']
        outcome(call(writer,create,draft_args('TEST109-A',70,'same-draft')),409)
        outcome(call(writer,create,draft_args('TEST109-A',60,'duplicate')),409)
        outcome(call(second,submit,trans_args(an,'other-owner')),404)
        check(count('purchase_requisition')==2 and available()==Decimal('1000.00'),'Idempotency conflicts, active duplicates and actor ownership enforced')
        bn=outcome(call(writer,create,draft_args('TEST109-B',60,'draft-b')),200)['requisitionNumber']
        async def compete(): return await asyncio.gather(session_call(writer,submit,trans_args(an,'submit-a'),'step110-submit-a'),session_call(writer,submit,trans_args(bn,'submit-b'),'step110-submit-b'))
        pair=asyncio.run(compete()); statuses=[p['httpStatus'] for p in pair]
        check(sorted(statuses)==[200,409] and available()==Decimal('400.00') and count('purchase_order')==1,'Concurrent MCP submissions cannot overcommit budget')
        wi=statuses.index(200); win,lose=(an,bn) if wi==0 else (bn,an); wk,lk=('submit-a','submit-b') if wi==0 else ('submit-b','submit-a')
        winner=outcome(pair[wi],200)
        check(winner['status']=='PENDING_APPROVAL' and winner['authorization']=='NOT_AUTHORIZED' and Decimal(str(winner['reservedAmount']))==Decimal('600.00') and count('approval_request',"status='PENDING'")==1,'Submission creates pending approval, never authorization')
        check(outcome(call(writer,submit,trans_args(win,wk)),200)==winner and count('purchase_order')==1,'MCP submission replay cannot duplicate reservation')
        cancelled=outcome(call(writer,cancel,trans_args(win,'cancel-winner')),200)
        check(cancelled['status']=='CANCELLED' and Decimal(str(cancelled['releasedAmount']))==Decimal('600.00') and available()==Decimal('1000.00'),'MCP cancellation releases budget atomically')
        check(outcome(call(writer,cancel,trans_args(win,'cancel-winner')),200)==cancelled,'MCP cancellation replay idempotent')
        outcome(call(writer,submit,trans_args(lose,lk)),200)
        outcome(call(writer,cancel,trans_args(lose,'cancel-loser')),200)
        check(available()==Decimal('1000.00') and count('purchase_order',"status<>'CANCELLED'")==0 and count('approval_history')==0 and count('approval_request',"status<>'CANCELLED'")==0,'Failed command retry works; all reservations released; zero issuance or approvals')
        check(count('procurement_transaction_audit')==7 and count('procurement_command')==7,'Exactly seven committed commands; no replay or rejected-command audit duplicates')
        check(a['correlationId'] in ('step110-draft-a','step110-draft-a-replay') and winner['correlationId']==('step110-submit-a' if wi==0 else 'step110-submit-b'),'Original successful correlation preserved through concurrent replay and submission')
        check(count('procurement_transaction_audit',"correlation_id='"+winner['correlationId']+"'")==1 and count('procurement_transaction_audit',"correlation_id='"+a['correlationId']+"'")==1,'Exact MCP request correlations persisted in transaction audit')
        check(count('procurement_transaction_audit',"authorized_client='"+exchanger['client']+"' AND correlation_id LIKE 'step110-%'")==7 and count('procurement_transaction_audit',"actor_subject='"+writer['subject']+"'")==6 and count('procurement_transaction_audit',"actor_subject='"+drafter['subject']+"'")==1,'Persisted JWT subject, exchanged client and correlation evidence match')
        return {'syntheticBudgetInitial':'1000.00','syntheticBudgetFinal':str(available()),'createdPurchaseOrders':count('purchase_order'),'issuedPurchaseOrders':0,'auditRecords':count('procurement_transaction_audit'),'retainedSyntheticDrafts':1,'tools':16}
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try: process.wait(timeout=15)
            except subprocess.TimeoutExpired: process.kill();process.wait()
        log.close();publisher.close()


def main():
    suffix=secrets.token_hex(5)
    db='procurement_step110_test_'+suffix
    app='p110_'+suffix
    account="'"+app+"'@'localhost'"
    app_password=secrets.token_urlsafe(32)+'aA9!'
    root_password=getpass.getpass('MySQL root password (isolated test database only): ')
    admin_name=input('Keycloak admin [admin]: ').strip() or 'admin'
    admin_password=getpass.getpass('Keycloak admin password (temporary test clients only): ')
    out=Path.home()/'.rollingstone'/'step110'/suffix
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    print('Acceptance evidence directory:',out,flush=True)
    proc=None; log=None; created=[]; db_created=False; user_created=False; result=None; cleanup_errors=[]
    failure=None; scope_id=None
    with tempfile.TemporaryDirectory(prefix='rollingstone110-') as work:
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
            import validate_procurement_transactions as prior
            role_set={'procurement.read','procurement.draft','procurement.submit'}
            exchanger=provision('step110-exchange-'+suffix,role_set,created)
            ep='/clients/'+k.client(exchanger['client'])['id']
            rep=k.get(ep);rep['serviceAccountsEnabled']=False
            rep['attributes']=dict(rep.get('attributes') or {},**{'standard.token.exchange.enabled':'true','access.token.lifespan':'300'})
            k.put(ep,rep)
            for kind in ('default','optional'):
                for item in k.get(ep+'/'+kind+'-client-scopes'):
                    k.call('DELETE',k.ROOT+ep+'/'+kind+'-client-scopes/'+item['id'])
            scope_name='access-step110-'+suffix
            k.post('/client-scopes',{'name':scope_name,'protocol':'openid-connect','attributes':{'include.in.token.scope':'true','display.on.consent.screen':'false'}})
            scope_id=next(s['id'] for s in k.get('/client-scopes') if s['name']==scope_name)
            # Provision exact audience directly; attach a dedicated scope solely as the access marker.
            prior.AUD=exchanger['client']
            try:
                writer=provision('step110-writer-'+suffix,role_set,created)
                second=provision('step110-owner-'+suffix,role_set,created)
                reader=provision('step110-reader-'+suffix,{'procurement.read'},created)
                drafter=provision('step110-drafter-'+suffix,{'procurement.read','procurement.draft'},created)
                outsider=provision('step110-outsider-'+suffix,role_set,created)
            finally: prior.AUD='procurement-api'
            redact=redact+tuple(x['secret'] for x in (exchanger,writer,second,reader,drafter,outsider))
            for actor in (writer,second,reader,drafter,outsider):
                k.put('/clients/'+k.client(actor['client'])['id']+'/optional-client-scopes/'+scope_id)
            check(True,'Six isolated Keycloak clients provisioned; exchange grant and access scope isolated')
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
            allowed=','.join(exchanger['client']+'='+x['subject'] for x in (writer,second,drafter))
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
            result=exercise_mcp(base,writer,second,reader,drafter,outsider,exchanger,scope_name,sql,out)
            audit_rows=sql("SELECT JSON_ARRAYAGG(JSON_OBJECT('operation',operation,'resource',resource_ref,'actor',actor_subject,'client',authorized_client,'correlationId',correlation_id,'evidence',evidence)) FROM procurement_transaction_audit")
            (out/'audit-evidence.json').write_text(json.dumps(json.loads(audit_rows),indent=2)+'\n')
            shutil.copy2(jar,out/'procurement-service.jar')
            os.chmod(out/'procurement-service.jar',0o600)
        except (Exception,KeyboardInterrupt) as exc:
            failure=exc
            details=traceback.format_exc()
            for secret in redact:
                if secret: details=details.replace(secret,'[REDACTED]')
            (out/'failure-traceback.txt').write_text(details)
            if log: log.flush()
            if (out/'mcp-service.log').exists():
                print('MCP service log (retained locally):',out/'mcp-service.log',flush=True)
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
            if created or scope_id:
                try: k.admin_token=k.token('master',{'grant_type':'password','client_id':'admin-cli','username':admin_name,'password':admin_password})
                except Exception as ex: cleanup_errors.append('Keycloak cleanup authentication: '+str(ex))
            for name in reversed(created):
                try:
                    c=k.client(name)
                    if c: k.call('DELETE',k.ROOT+'/clients/'+c['id'])
                except Exception as ex: cleanup_errors.append('Temporary Keycloak client '+name+': '+str(ex))
            if scope_id:
                try: k.call('DELETE',k.ROOT+'/client-scopes/'+scope_id)
                except Exception as ex: cleanup_errors.append('Temporary client scope: '+str(ex))
            if not cleanup_errors:
                print('PASS: temporary services, database, account, Keycloak clients and scope cleaned up',flush=True)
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
            raise SystemExit('FAIL: Step 110 acceptance; see '+str(out/'acceptance.json'))
    print('PASS: STEP 110 TRANSACTIONAL PROCUREMENT MCP ACCEPTANCE (isolated synthetic data; no live purchasing)',flush=True)
    print('Existing services and Alex remain unchanged. Evidence:',out,flush=True)

if __name__=='__main__': main()
