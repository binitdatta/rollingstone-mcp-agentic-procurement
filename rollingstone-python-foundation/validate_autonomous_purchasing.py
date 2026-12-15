#!/usr/bin/env python3
"""Step 113: isolated real MCP / token exchange / REST / MySQL acceptance."""
import sys
import traceback
from validate_procurement_approvals import provision_humans, refresh_human, expected
from alex_purchase_workflow import Journal, plan
from replenishment_engine import assess
from validate_procurement_transactions import (dt,getpass,json,os,Path,secrets,shutil,socket,subprocess,tempfile,time,Decimal,URLError,k,ROOT,PACKAGE,JAVA,AUD,PASSED,require,check,config,mysql,provision,http)
DOA=ROOT/"step111-doa"
APPROVAL=ROOT/"step112-approval"
ISSUANCE=ROOT/"step113-purchasing"

def exercise_mcp(base, writer, second, reader, drafter, outsider, exchanger, scope_name, sql, out, humans, app_sql):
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
                'STEP110_AUDIT_DIR':str(out/'mcp-audit'),'ROLLINGSTONE_CORRELATION_HEADER':'X-Correlation-ID','STEP113_ISSUANCE_ENABLED':'true'})
    def token_for(who):
        token=k.token(k.REALM,{'grant_type':'client_credentials','client_id':who['client'],'client_secret':who['secret'],'scope':scope_name})
        claims=k.claims(token)
        require(k.audiences(claims)=={exchanger['client']} and claims['sub']==who['subject'] and claims['azp']==who['client'] and set(claims.get('realm_access',{}).get('roles',[]))==who['roles'] and scope_name in claims.get('scope','').split(),'MCP subject token mismatch')
        return token
    publisher=create_default_audit_publisher(audit_directory=str(out/'client-audit'),application_name='step113-client',console_enabled=False,durable_write=True,fail_on_error=True)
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
            context=create_execution_context(actor_name='step113-acceptance',actor_type=ActorType.AI_EMPLOYEE,application_name='step113-client',correlation_id=correlation or 'step113-'+secrets.token_hex(12))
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
        def draft_args(offer,qty,key): return {'offer_code':offer,'quantity':qty,'required_by':(dt.datetime.now(dt.timezone.utc).date()+dt.timedelta(days=7)).isoformat(),'justification':'Step 113 synthetic acceptance only','decision_reference':'STEP113-'+key,'idempotency_key':key}
        def trans_args(number,key): return {'requisition_number':number,'idempotency_key':key}
        def outcome(payload,status):
            require(payload.get('httpStatus')==status and payload.get('success')==(status==200),f'Expected {status}, got {payload}')
            return payload.get('data',payload)
        def available(): return Decimal(sql('SELECT available_amount FROM v_procurement_budget_availability'))
        def count(table,where='1=1'): return int(sql('SELECT COUNT(*) FROM '+table+' WHERE '+where))
        # Trusted synthetic sourcing, budget and approval fixtures only.
        sql('UPDATE procurement_budget SET allocated_amount=3000')
        import re
        for actor in (writer,second):
            sub=actor['subject']; require(re.fullmatch(r'[A-Za-z0-9._:-]{1,150}',sub),'Unsafe fixture subject')
            sql(f"INSERT INTO procurement_doa_policy(actor_subject,policy_version,currency,uom,autonomous_qty,autonomous_amount,manager_qty,manager_amount,director_qty,director_amount,executive_allowed,effective_from,enabled,approved_by,evidence_ref) VALUES('{sub}',1,'USD','EA',100,2500,500,10000,2000,50000,0,UTC_DATE()-INTERVAL 1 DAY,TRUE,'synthetic-admin','STEP113')")
        sql("INSERT INTO procurement_doa_risk(offer_code,offer_version,risk,valid_until,reviewed_by,evidence_ref) SELECT offer_code,version,'CLEAR',UTC_TIMESTAMP(6)+INTERVAL 1 DAY,'synthetic-reviewer','STEP113' FROM procurement_sourcing_offer WHERE enabled=1")
        sql(f"INSERT INTO procurement_issuance_grant(doa_policy_id,doa_policy_version,approval_policy_id,offer_code,offer_version,enabled,valid_until,approved_by,evidence_ref) SELECT d.id,d.policy_version,a.id,o.offer_code,o.version,TRUE,UTC_TIMESTAMP(6)+INTERVAL 1 DAY,'synthetic-admin','STEP113-AUTO-GRANT' FROM procurement_doa_policy d CROSS JOIN approval_policy a CROSS JOIN procurement_sourcing_offer o WHERE d.actor_subject='{writer['subject']}' AND a.policy_code='TEST109-POLICY' AND o.offer_code IN ('TEST109-A','TEST109-B','TEST109-C')")
        def amounts(): return tuple(Decimal(v) for v in sql('SELECT available_amount,reserved_amount,committed_amount FROM v_procurement_budget_availability').split('\t'))
        def intent(offer_code,qty,occurrence):
            # Synthetic inventory/supplier observations; execute the actual Step 108 pure engine.
            # Procurement write path below is live MCP / OAuth / REST / MySQL.
            day=dt.datetime.now(dt.timezone.utc).date(); sku='TEST109-SKU-'+offer_code[-1]
            common={'warehouseCode':'TEST109-DC','productSku':sku}
            candidate={**common,'availableQty':0,'targetStockQty':qty,'reorderPointQty':10,'safetyStockQty':5,'grossReplenishmentQty':qty}
            policy={**common,'enabled':True,'targetStockQty':qty,'reorderPointQty':10,'safetyStockQty':5,'orderMultiple':10,'planningLeadDays':7}
            inventory={**common,'availableQty':0,'uom':'EA'}
            supplier={'supplierCode':'TEST109-SUP','status':'ACTIVE','qualificationStatus':'QUALIFIED','riskLevel':'LOW'}
            hist={**common,'poNumber':'SYNTHETIC-HISTORY','lineNumber':1,'supplierCode':'TEST109-SUP','status':'CLOSED','uom':'EA','unitPrice':'10.00'}
            header={'poNumber':'SYNTHETIC-HISTORY','warehouseCode':'TEST109-DC','supplierCode':'TEST109-SUP','status':'CLOSED','currency':'USD','orderDate':day.isoformat()}
            budget={'warehouseCode':'TEST109-DC','currency':'USD','status':'OPEN','budgetCode':'TEST109-BUDGET','periodStart':day.isoformat(),'periodEnd':(day+dt.timedelta(days=30)).isoformat(),'availableAmount':str(amounts()[0])}
            report=assess(candidate,policy,inventory,[],[],[],[supplier],[hist],[header],[budget],[],as_of=day)
            require(report['conservativeRoundedQty']==qty and not report['flags'],'Synthetic assessment failed')
            return plan(report,{**common,'uom':'EA','offerCode':offer_code},occurrence)
        fake='PR-'+'0'*32
        outcome(call(reader,create,draft_args('TEST109-A',60,'reader-draft')),403)
        outcome(call(drafter,submit,trans_args(fake,'drafter-submit')),403)
        check(count('purchase_requisition')==0,'Read-only and draft-only mutations denied')
        journal=Journal(out/'purchase-checkpoints.sqlite3')
        try:
            first_intent=intent('TEST109-A',60,'synthetic-schedule-A')
            due=int(time.time())
            journal.schedule(first_intent,due)
            check(journal.run_due(due-1,lambda n,a:(_ for _ in ()).throw(RuntimeError('Early execution'))) is None,'Persistent occurrence cannot run before scheduled time')
            # Simulate lost response after a real remote commit, before local checkpoint.
            def lose(name,args):
                result=call(writer,name,args)
                if name==submit and result.get('success'): raise RuntimeError('Simulated lost submission response')
                return result
            try: journal.run_due(due,lose)
            except RuntimeError as e: require(str(e)=='Simulated lost submission response','Unexpected first run failure')
            else: raise RuntimeError('Expected simulated lost response')
            check(count('purchase_order',"status='ISSUED' AND issued_at IS NOT NULL")==1 and amounts()==(Decimal(2400),Decimal(0),Decimal(600)),'Autonomous issuance committed exactly $600 before lost response')
            journal.close(); journal=Journal(out/'purchase-checkpoints.sqlite3')
            first=journal.resume(first_intent['id'],lambda n,a:call(writer,n,a))
            check(first['authorization']=='AUTONOMOUS_ISSUED' and count('purchase_order')==1 and count('procurement_issuance_outbox')==1 and count('approval_history')==0 and count('approval_request')==0,'Crash resume uses original keys; no duplicate order or fabricated human approval')
            replay=journal.resume(first_intent['id'],lambda n,a:(_ for _ in ()).throw(RuntimeError('Unexpected remote call')))
            check(replay==first,'Completed journal replay avoids remote mutation')
            outcome(call(writer,create,draft_args('TEST109-A',60,'repeat-sku')),409)
            check(count('purchase_order')==1,'Outstanding issued SKU blocks duplicate replenishment across cycles')
            second_intent=intent('TEST109-B',80,'synthetic-schedule-B')
            journal.schedule(second_intent,due)
            pending=journal.run_due(due,lambda n,a:call(writer,n,a))
            check(pending['status']=='PENDING_APPROVAL' and pending['doaDecision']=='HUMAN_APPROVAL' and pending['requiredRole']=='procurement.manager.approve' and amounts()==(Decimal(1600),Decimal(800),Decimal(600)),'Aggregate authority and higher baseline quorum route second order to manager')
            # Manager roles were assigned to the two disposable approvers during provisioning.
            for h in humans[:2]: refresh_human(h)
            ar=pending['approvalRequestId']; path='/api/v1/procurement/approvals/'+str(ar)+'/decision'
            body={'action':'APPROVE','comment':'Synthetic reviewed evidence'}
            partial=expected(http(base,'POST',path,humans[0]['token'],'step113-first-human',body),200,'First vote')
            check(partial['status']=='PENDING' and count('procurement_issuance_outbox')==1 and amounts()==(Decimal(1600),Decimal(800),Decimal(600)),'Partial human quorum cannot issue or commit')
            expected(http(base,'POST',path,humans[0]['token'],'step113-duplicate-human',body),409,'Duplicate human vote')
            final=expected(http(base,'POST',path,humans[1]['token'],'step113-final-human',body),200,'Final vote')
            check(final['authorization']=='HUMAN_APPROVED_ISSUED' and final['status']=='ISSUED' and amounts()==(Decimal(1600),Decimal(0),Decimal(1400)),'Distinct final human vote issues and commits exactly once')
            check(expected(http(base,'POST',path,humans[1]['token'],'step113-final-human',body),200,'Replay final vote')==final and count('procurement_issuance_outbox')==2,'Human final vote replay does not duplicate issuance')
            ungranted=outcome(call(second,create,draft_args('TEST109-C',10,'ungranted-draft')),200)
            waiting=outcome(call(second,submit,trans_args(ungranted['requisitionNumber'],'ungranted-submit')),200)
            check(waiting['status']=='PENDING_APPROVAL' and waiting['doaDecision']=='AUTONOMOUS_ELIGIBLE' and count('procurement_issuance_outbox')==2,'Missing administrator issuance grant preserves mandatory human approval')
            outcome(call(second,cancel,trans_args(ungranted['requisitionNumber'],'ungranted-cancel')),200)
            sql("UPDATE procurement_doa_risk SET risk='BLOCK' WHERE offer_code='TEST109-C'")
            blocked=outcome(call(writer,create,draft_args('TEST109-C',10,'blocked-draft')),200)
            outcome(call(writer,submit,trans_args(blocked['requisitionNumber'],'blocked-submit')),409)
            check(count('purchase_order')==3 and amounts()==(Decimal(1600),Decimal(0),Decimal(1400)),'Prohibited source cannot issue, reserve or commit funds')
            outcome(call(writer,cancel,trans_args(blocked['requisitionNumber'],'blocked-cleanup')),200)
            for statement in ("UPDATE procurement_issuance_grant SET enabled=0","DELETE FROM procurement_issuance_outbox"):
                app_sql(statement,expect_denied=True)
            check(count('procurement_issuance_outbox',"authorization_mode='AUTONOMOUS'")==1 and count('procurement_issuance_outbox',"authorization_mode='HUMAN_QUORUM'")==1 and count('procurement_doa_evaluation')==3 and count('approval_history')==2,'Distinct immutable issuance and authority evidence; no machine approval votes')
            check(count('procurement_issuance_outbox i JOIN procurement_transaction_audit a ON i.correlation_id=a.correlation_id AND BINARY i.actor_subject=a.actor_subject')==2,'Issuance evidence linked to actor and transaction correlation')
            return {'syntheticBudgetInitial':'3000.00','available':'1600.00','reserved':'0.00','committed':'1400.00','issuedPurchaseOrders':2,'autonomousIssued':1,'humanApprovedIssued':1,'externalSupplierTransmissions':0,'humanVotes':2,'llmCalls':0}
        finally: journal.close()
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try: process.wait(timeout=15)
            except subprocess.TimeoutExpired: process.kill();process.wait()
        log.close();publisher.close()


def main():
    suffix=secrets.token_hex(5)
    db='procurement_step113_test_'+suffix
    app='p113_'+suffix
    account="'"+app+"'@'localhost'"
    app_password=secrets.token_urlsafe(32)+'aA9!'
    root_password=getpass.getpass('MySQL root password (isolated test database only): ')
    admin_name=input('Keycloak admin [admin]: ').strip() or 'admin'
    admin_password=getpass.getpass('Keycloak admin password (temporary test clients only): ')
    out=Path.home()/'.rollingstone'/'step113'/suffix
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    print('Acceptance evidence directory:',out,flush=True)
    proc=None; log=None; created=[]; db_created=False; user_created=False; result=None; cleanup_errors=[]
    failure=None; scope_id=None; users=[]; roles_created=[]
    with tempfile.TemporaryDirectory(prefix='rollingstone113-') as work:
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
            for name,package in [('Authority',DOA),('Approval',APPROVAL)]:
                subprocess.run(['javac','-cp',str(classes),'-d',str(classes),str(rules.with_name(name+'Rules.java')),str(package/(name+'RulesCheck.java'))],check=True)
                subprocess.run(['java','-cp',str(classes),name+'RulesCheck'],check=True)
            subprocess.run(['javac','-cp',str(classes),'-d',str(classes),str(rules.with_name('IssuanceRules.java')),str(ISSUANCE/'IssuanceRulesCheck.java')],check=True)
            subprocess.run(['java','-cp',str(classes),'IssuanceRulesCheck'],check=True)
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
            exchanger=provision('step113-exchange-'+suffix,role_set,created)
            ep='/clients/'+k.client(exchanger['client'])['id']
            rep=k.get(ep);rep['serviceAccountsEnabled']=False
            rep['attributes']=dict(rep.get('attributes') or {},**{'standard.token.exchange.enabled':'true','access.token.lifespan':'300'})
            k.put(ep,rep)
            for kind in ('default','optional'):
                for item in k.get(ep+'/'+kind+'-client-scopes'):
                    k.call('DELETE',k.ROOT+ep+'/'+kind+'-client-scopes/'+item['id'])
            scope_name='access-step113-'+suffix
            k.post('/client-scopes',{'name':scope_name,'protocol':'openid-connect','attributes':{'include.in.token.scope':'true','display.on.consent.screen':'false'}})
            scope_id=next(s['id'] for s in k.get('/client-scopes') if s['name']==scope_name)
            # Provision exact audience directly; attach a dedicated scope solely as the access marker.
            prior.AUD=exchanger['client']
            try:
                writer=provision('step113-writer-'+suffix,role_set,created)
                second=provision('step113-owner-'+suffix,role_set,created)
                reader=provision('step113-reader-'+suffix,{'procurement.read'},created)
                drafter=provision('step113-drafter-'+suffix,{'procurement.read','procurement.draft'},created)
                outsider=provision('step113-outsider-'+suffix,role_set,created)
            finally: prior.AUD='procurement-api'
            redact=redact+tuple(x['secret'] for x in (exchanger,writer,second,reader,drafter,outsider))
            for actor in (writer,second,reader,drafter,outsider):
                k.put('/clients/'+k.client(actor['client'])['id']+'/optional-client-scopes/'+scope_id)
            k.admin_token=k.token('master',{'grant_type':'password','client_id':'admin-cli','username':admin_name,'password':admin_password})
            humans=provision_humans(suffix,created,users,roles_created)
            for h in humans[:2]:
                k.post('/users/'+h['subject']+'/role-mappings/realm',[k.get('/roles/procurement.manager.approve')])
                h['roles'].add('procurement.manager.approve')
                refresh_human(h)
            redact=redact+tuple(x['password'] for x in humans)+tuple(x['secret'] for x in humans)
            check(True,'Isolated Keycloak machine and human actors provisioned')
            root_sql('CREATE DATABASE `'+db+'` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;');db_created=True
            root_sql("CREATE USER "+account+" IDENTIFIED BY '"+app_password+"';");user_created=True
            sql((PACKAGE/'acceptance-base.sql').read_text())
            sql((PACKAGE/'migration.sql').read_text())
            sql((PACKAGE/'permissions.template.sql').read_text().replace('__DB__',db).replace('__ACCOUNT__',account))
            sql((PACKAGE/'acceptance-fixture.sql').read_text())
            for package in (DOA,APPROVAL,ISSUANCE):
                sql((package/'migration.sql').read_text())
                sql((package/'permissions.template.sql').read_text().replace('__DB__',db).replace('__ACCOUNT__',account))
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
                                   '--rollingstone.procurement.doa.enabled=true','--rollingstone.procurement.approvals.enabled=true','--rollingstone.procurement.issuance.enabled=true',
                                   '--rollingstone.procurement.approvals.allowed-humans='+','.join(h['client']+'='+h['subject'] for h in humans[:3]),'--management.tracing.enabled=false'],env=env,stdout=log,stderr=subprocess.STDOUT)
            for _ in range(60):
                require(proc.poll() is None,'Isolated Java service exited; see service.log')
                try:
                    if http(base,'GET','/actuator/health')[0]==200: break
                except (URLError,TimeoutError,ConnectionError): pass
                time.sleep(1)
            else: raise RuntimeError('Isolated service did not become healthy; see service.log')
            check(True,'Independent Java procurement service healthy on loopback')
            result=exercise_mcp(base,writer,second,reader,drafter,outsider,exchanger,scope_name,sql,out,humans,app_sql)
            audit_rows=sql("SELECT JSON_ARRAYAGG(JSON_OBJECT('operation',operation,'resource',resource_ref,'actor',actor_subject,'client',authorized_client,'correlationId',correlation_id,'evidence',evidence)) FROM procurement_transaction_audit")
            (out/'audit-evidence.json').write_text(json.dumps(json.loads(audit_rows),indent=2)+'\n')
            (out/'issuance-evidence.json').write_text(json.dumps(json.loads(sql("SELECT JSON_ARRAYAGG(JSON_OBJECT('order',purchase_order_id,'mode',authorization_mode,'actor',actor_subject,'correlation',correlation_id,'payload',payload)) FROM procurement_issuance_outbox")),indent=2)+'\n')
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
            for uid in reversed(users):
                try: k.call('DELETE',k.ROOT+'/users/'+uid)
                except Exception as ex: cleanup_errors.append('Temporary human user: '+str(ex))
            for name in reversed(created):
                try:
                    c=k.client(name)
                    if c: k.call('DELETE',k.ROOT+'/clients/'+c['id'])
                except Exception as ex: cleanup_errors.append('Temporary Keycloak client '+name+': '+str(ex))
            if scope_id:
                try: k.call('DELETE',k.ROOT+'/client-scopes/'+scope_id)
                except Exception as ex: cleanup_errors.append('Temporary client scope: '+str(ex))
            for role in reversed(roles_created):
                try: k.call('DELETE',k.ROOT+'/roles/'+role)
                except Exception as ex: cleanup_errors.append('Temporary role: '+str(ex))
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
            raise SystemExit('FAIL: Step 113 acceptance; see '+str(out/'acceptance.json'))
    print('PASS: STEP 113 AUTONOMOUS PURCHASING ACCEPTANCE (isolated synthetic data; no external supplier transmission)',flush=True)
    print('Existing services and Alex remain unchanged. Evidence:',out,flush=True)

if __name__=='__main__': main()
