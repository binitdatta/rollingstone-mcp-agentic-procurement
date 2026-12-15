#!/usr/bin/env python3
"""One-shot MySQL acceptance and actual read-only MCP assessment, no purchasing."""
import concurrent.futures as cf
import getpass,json,os,secrets,subprocess,sys,tempfile
from pathlib import Path
from rollingstone_governance.runtime_budget import Ledger,Guard,Denied
from governed_replenishment import READ_TOOLS,run as assess_live
ROOT=Path(__file__).resolve().parent.parent
PKG=ROOT/'step115-governance'

def main():
    import mysql.connector
    suffix=secrets.token_hex(5); db='governance_step115_test_'+suffix; user='gov115_'+suffix
    password=secrets.token_hex(32); root_password=getpass.getpass('MySQL root password (temporary governance database only): ')
    if any(ch in root_password for ch in '\r\n\x00'): raise ValueError('Unsupported MySQL password characters')
    out=Path.home()/'.rollingstone'/'step115'/suffix; out.mkdir(parents=True,mode=0o700); os.chmod(out,0o700)
    report={'status':'FAIL','assertions':[],'cleanupErrors':[],'result':None}; created_db=False; created_user=False
    def check(condition,description):
        if not condition: raise RuntimeError(description)
        report['assertions'].append(description); print('PASS:',description,flush=True)
    def deny(fn,reason):
        try: fn()
        except Denied as e: return str(e)==reason
        return False
    def write(name,data):
        fd=os.open(out/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as f: json.dump(data,f,indent=2,default=str,allow_nan=False)
    print('Evidence:',out,flush=True)
    with tempfile.TemporaryDirectory() as temp:
        cfg=Path(temp)/'root.cnf'; fd=os.open(cfg,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(fd,'w') as f: f.write('[client]\npassword="'+root_password.replace('\\','\\\\').replace('"','\\"')+'"\n')
        def sql(query,database=None):
            cmd=['mysql','--defaults-extra-file='+str(cfg),'--user=root','--host=localhost','--batch','--raw','--skip-column-names']
            if database: cmd+=['--database='+database]
            p=subprocess.run(cmd,input=query,text=True,capture_output=True,timeout=60)
            if p.returncode: raise RuntimeError('MySQL admin operation failed: '+p.stderr.replace(password,'[REDACTED]').replace(root_password,'[REDACTED]')[:1000] if root_password else 'MySQL admin operation failed')
            return p.stdout.strip()
        def connect(): return mysql.connector.connect(host='127.0.0.1',port=3306,user=user,password=password,database=db,connection_timeout=10)
        def app_denied(statement):
            c=connect()
            try:
                cur=c.cursor()
                try: cur.execute(statement)
                except mysql.connector.Error as exc: return exc.errno in (1142,1143)
                finally: cur.close(); c.rollback()
                return False
            finally: c.close()
        try:
            version=sql('SELECT VERSION();'); print('MySQL version:',version,flush=True)
            sql('CREATE DATABASE `'+db+'` CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;'); created_db=True
            sql("CREATE USER '"+user+"'@'localhost' IDENTIFIED BY '"+password+"';"); created_user=True
            sql((PKG/'schema.sql').read_text(),db)
            sql((PKG/'grants.template.sql').read_text().replace('__DB__',db).replace('__USER__',user))
            sql("INSERT INTO governance_runtime_policy VALUES ('AI-EMP-001',1,100,20,0,0,0,0,1),('TEST-115',1,100,2,2,1000,1000000,1000000,1); INSERT INTO governance_runtime_guard VALUES ('AI-EMP-001'),('TEST-115'); INSERT INTO governance_runtime_tool VALUES ('TEST-115','inventory:test',1); INSERT INTO governance_runtime_price VALUES ('synthetic-model',1,1,1000,1000,1000,1000);",db)
            for tool in READ_TOOLS: sql("INSERT INTO governance_runtime_tool VALUES('AI-EMP-001','"+tool+"',1);",db)
            test=Ledger(connect,'TEST-115'); live=Ledger(connect)
            check(all(app_denied(s) for s in ('UPDATE governance_runtime_policy SET enabled=0','UPDATE governance_runtime_price SET input_rate=0','UPDATE governance_runtime_tool SET enabled=0','DELETE FROM governance_runtime_event','UPDATE governance_runtime_event SET reason=\'fake\'')),'Restricted account cannot rewrite policies, pricing, tool permissions or audit evidence')
            a,b=test.start('step115-concurrent-a'),test.start('step115-concurrent-b')
            def attempt(r):
                try: return (r,test.reserve(r,'LLM','synthetic-model',input_ceiling=400,output_ceiling=200))
                except Denied as e: return (r,str(e))
            with cf.ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(attempt,(a,b)))
            winners=[(r,c) for r,c in results if c!='DAILY_COST_LIMIT']; losers=[r for r,c in results if c=='DAILY_COST_LIMIT']
            check(len(winners)==1 and len(losers)==1,'Concurrent 600000 nano-USD reservations against 1000000 ceiling: exactly one admitted')
            r,c=winners[0]; sql("UPDATE governance_runtime_price SET input_rate=2000,price_version=2 WHERE model_name='synthetic-model';",db)
            check(test.settle(r,c,'SUCCEEDED',(200,100,0,0))=='SUCCEEDED' and test.summary(r)['calls'][0]['actual_cost']==300000,'Actual usage settled using original versioned price, not changed rate')
            test.finish(r,True); test.finish(losers[0],False)
            r=test.start('step115-tool-limit'); g=Guard(test,r)
            check(deny(lambda:g.command('procurement:write',lambda:(_ for _ in ()).throw(AssertionError('denied callback invoked'))),'TOOL_NOT_ALLOWED'),'Unlisted write denied before callback')
            for _ in range(2): g.command('inventory:test',lambda:{'success':True})
            check(deny(lambda:g.command('inventory:test',lambda:None),'TOOL_CALL_LIMIT'),'Tool call cap enforced before third invocation'); test.finish(r,True)
            r=test.start('step115-suspend'); sql("UPDATE governance_runtime_policy SET enabled=0 WHERE employee_code='TEST-115';",db)
            check(deny(lambda:test.reserve(r,'TOOL','inventory:test'),'EMPLOYEE_SUSPENDED') and deny(lambda:test.start('step115-denied-start'),'EMPLOYEE_SUSPENDED'),'Emergency suspension blocks new execution and new calls in active execution');test.finish(r,False)
            sql("UPDATE governance_runtime_policy SET enabled=1 WHERE employee_code='TEST-115';",db)
            r=test.start('step115-uncertain'); c=test.reserve(r,'LLM','synthetic-model',input_ceiling=100,output_ceiling=100); test.settle(r,c,'UNCERTAIN');test.finish(r,False)
            check(test.summary(r)['calls'][0]['actual_cost'] is None and deny(lambda:test.reserve(test.start('step115-uncertain-next'),'LLM','synthetic-model',input_ceiling=1,output_ceiling=1),'MODEL_USAGE_RECONCILIATION_REQUIRED'),'Lost model response retains cost hold and blocks additional model calls')
            r=live.start('step115-no-paid-calls'); check(deny(lambda:live.reserve(r,'LLM','synthetic-model',input_ceiling=1,output_ceiling=1),'LLM_CALL_LIMIT'),'Operational read-only policy prohibits all paid LLM calls');live.finish(r,False)
            print('Running actual four-domain MCP replenishment assessment under governance limits...',flush=True)
            assessment=assess_live(live); write('live-assessment.json',assessment); summary=live.summary(assessment['governanceRunId']); write('live-governance.json',summary)
            check(summary['state']=='SUCCEEDED' and summary['correlation_id']==assessment['correlationId'] and len(summary['calls'])==assessment['toolCalls'] and 0<len(summary['calls'])<=20 and all(x['kind']=='TOOL' and x['state']=='SUCCEEDED' and x['actual_cost']==0 for x in summary['calls']),'Actual four-domain assessment: all MCP tool admissions and settlements persisted; zero paid calls')
            check(assessment['authorization']=='NOT_AUTHORIZED' and assessment['purchases']==0,'Live assessment remains read-only; no purchasing')
            n=int(sql("SELECT COUNT(*) FROM governance_runtime_event WHERE event_type='DENIED';",db)); check(n>=6,'Denial evidence persisted across transactions')
            report['result']={'toolCalls':assessment['toolCalls'],'llmCalls':0,'llmCostUsd':'0.00','purchases':0,'conservativeQty':assessment['conservativeRoundedQty'],'correlationId':assessment['correlationId'],'denialEvents':n}; report['status']='PASS'
        except BaseException as e:
            report['error']=type(e).__name__+': '+str(e).replace(password,'[REDACTED]')[:500]; print('FAIL:',report['error'],flush=True)
        finally:
            if created_user:
                try: sql("DROP USER '"+user+"'@'localhost';")
                except Exception: report['cleanupErrors'].append('temporary account cleanup failed')
            if created_db:
                try: sql('DROP DATABASE `'+db+'`;')
                except Exception: report['cleanupErrors'].append('temporary database cleanup failed')
            if report['cleanupErrors']: report['status']='FAIL'
            write('acceptance.json',report); print(json.dumps(report,indent=2),flush=True)
    if report['status']!='PASS': return 1
    print('PASS: STEP 115 GOVERNANCE AND COST ACCEPTANCE (isolated ledger; live read-only assessment)',flush=True);return 0
if __name__=='__main__': sys.exit(main())
