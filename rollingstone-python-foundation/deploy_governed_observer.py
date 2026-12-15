"""Optional explicit deployment of a persistent, read-only Step 107 governed observer on macOS.
No Java or Keycloak changes. Only --replace-existing authorizes stopping the verified old worker.
"""
import argparse
import getpass
import json
import os
import platform
import plistlib
import re
import secrets
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from governed_observer import HOME,CONFIG,ROOT,DB,USER,TOOL,connector,read_config
from rollingstone_governance.runtime_budget import Ledger
from validate_procurement_transactions import config,mysql,http,require

LABEL='com.rollingstone.alex.governed-observer'
PLIST=Path.home()/'Library/LaunchAgents'/(LABEL+'.plist')
DOMAIN=f'gui/{os.getuid()}'
TARGET=DOMAIN+'/'+LABEL
LOG=HOME/'observer.log'


def launchctl(*args,check=True):
    p=subprocess.run(['launchctl',*args],capture_output=True,text=True,timeout=150)
    if check and p.returncode: raise RuntimeError('launchctl '+args[0]+' failed: '+p.stderr.strip()[:500])
    return p


def running(): return launchctl('print',TARGET,check=False).returncode==0


def find_old_workers():
    """Only match our exact Python entry point, current UID and verified repo cwd."""
    p=subprocess.run(['ps','-axo','pid=,uid=,command='],capture_output=True,text=True,check=True,timeout=10)
    matches=[]
    for line in p.stdout.splitlines():
        fields=line.strip().split(None,2)
        if len(fields)!=3 or fields[1]!=str(os.getuid()): continue
        try: argv=shlex.split(fields[2])
        except ValueError: continue
        if not argv or not re.fullmatch(r'python(?:\d+(?:\.\d+)*)?',Path(argv[0]).name.lower()): continue
        scripts=[x for x in argv[1:] if Path(x).name=='alex_autonomous_worker.py']
        if len(scripts)!=1: continue
        pid=int(fields[0]); script=Path(scripts[0])
        if script.is_absolute(): valid=script.resolve()==(ROOT/'alex_autonomous_worker.py').resolve()
        else:
            cwd=subprocess.run(['lsof','-a','-p',str(pid),'-d','cwd','-Fn'],capture_output=True,text=True,timeout=10)
            paths=[x[1:] for x in cwd.stdout.splitlines() if x.startswith('n')]
            valid=len(paths)==1 and (Path(paths[0])/script).resolve()==(ROOT/'alex_autonomous_worker.py').resolve()
        if not valid: raise RuntimeError('Found old worker whose repo cannot be verified; stop it in its own terminal before deployment')
        matches.append(pid)
    return matches


def stop_verified_workers(pids):
    for pid in pids:
        if pid in find_old_workers(): os.kill(pid,signal.SIGTERM)
    deadline=time.monotonic()+20
    while find_old_workers():
        if time.monotonic()>=deadline: raise RuntimeError('Old worker did not stop; no duplicate worker launched')
        time.sleep(1)


def provision(sql):
    if CONFIG.exists():
        cfg=read_config(); db=connector(cfg)();db.close();return cfg
    require(sql("SELECT COUNT(*) FROM information_schema.SCHEMATA WHERE SCHEMA_NAME='"+DB+"'")=='0','Observer database already exists but private credential is missing; refusing to replace it')
    require(sql("SELECT COUNT(*) FROM mysql.user WHERE user='"+USER+"' AND host='localhost'")=='0','Observer account already exists; refusing to replace it')
    password=secrets.token_hex(32);created_db=False;created_user=False
    try:
        sql('CREATE DATABASE `'+DB+'` CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;');created_db=True
        sql(f"CREATE USER '{USER}'@'localhost' IDENTIFIED BY '{password}';");created_user=True
        sql((ROOT.parent/'step115-governance/schema.sql').read_text(),DB)
        sql((ROOT.parent/'step115-governance/grants.template.sql').read_text().replace('__DB__',DB).replace('__USER__',USER))
        sql("INSERT INTO governance_runtime_policy VALUES ('AI-EMP-001',1,100,1,0,0,0,0,1); INSERT INTO governance_runtime_guard VALUES ('AI-EMP-001'); INSERT INTO governance_runtime_tool VALUES ('AI-EMP-001','"+TOOL+"',1);",DB)
        cfg={'database':DB,'user':USER,'password':password}
        fd=os.open(CONFIG,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as f:json.dump(cfg,f);f.flush();os.fsync(f.fileno())
        return cfg
    except BaseException:
        if not CONFIG.exists():
            if created_user:sql(f"DROP USER '{USER}'@'localhost';")
            if created_db:sql('DROP DATABASE `'+DB+'`;')
        raise


def write_plist():
    require(sys.executable and Path(sys.executable).is_absolute(),'Activate the existing Python virtual environment')
    spec={'Label':LABEL,'ProgramArguments':[sys.executable,'-u',str(ROOT/'governed_observer.py')],
          'WorkingDirectory':str(ROOT),'RunAtLoad':True,'KeepAlive':True,'ThrottleInterval':10,'ExitTimeOut':120,
          'StandardOutPath':str(LOG),'StandardErrorPath':str(LOG),'ProcessType':'Background'}
    contents=plistlib.dumps(spec)
    PLIST.parent.mkdir(parents=True,exist_ok=True)
    if PLIST.exists():require(PLIST.read_bytes()==contents,'Existing launch agent differs; refusing to overwrite it')
    else:
        fd=os.open(PLIST,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as f:f.write(contents)
    fd=os.open(LOG,os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o600);os.close(fd)


def validate_operational(sql,cfg,sid,interval,version,baseline):
    changed=False; ledger=Ledger(connector(cfg))
    try:
        if interval!=60:
            result=sql(f"UPDATE execution_schedule SET interval_seconds=60,version=version+1 WHERE id={sid} AND version={version} AND interval_seconds={interval}; SELECT ROW_COUNT();",'ai_employee_db')
            require(result=='1','Schedule changed concurrently; no acceleration applied');changed=True
        print('Operational acceptance: waiting for a real Quartz occurrence; temporary 60-second interval',flush=True)
        query=f"""SELECT JSON_OBJECT('run',x.run_code,'correlation',x.correlation_id,'trigger',x.trigger_type,'attempts',x.attempt_count,'leaseCleared',x.lease_owner IS NULL AND x.lease_expires_at IS NULL,'evidence',c.state_data) FROM execution_run x JOIN execution_checkpoint c ON c.run_id=x.id WHERE x.id>{baseline} AND x.schedule_id={sid} AND x.status='SUCCEEDED' AND JSON_EXTRACT(c.state_data,'$.governanceRunId') IS NOT NULL ORDER BY x.id LIMIT 1"""
        deadline=time.monotonic()+270
        while time.monotonic()<deadline:
            require(running(),'Launch agent not loaded; see '+str(LOG))
            raw=sql(query,'ai_employee_db')
            if raw:
                row=json.loads(raw); e=row['evidence']; gid=e['governanceRunId']; summary=ledger.summary(gid)
                require(row['trigger']=='SCHEDULED' and row['attempts']==1 and row['leaseCleared']==1 and e['purchases']==0 and e['llmCalls']==0 and e['toolCalls']==1 and e['tool']=='get_replenishment_candidates','Operational execution evidence mismatch')
                require(summary['state']=='SUCCEEDED' and summary['correlation_id']==row['correlation']==e['correlationId'] and len(summary['calls'])==1 and summary['calls'][0]['target']==TOOL and summary['calls'][0]['state']=='SUCCEEDED' and summary['calls'][0]['actual_cost']==0,'Operational governance evidence mismatch')
                path=HOME/('acceptance-'+row['run']+'.json');fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,'w') as f:json.dump({'execution':row,'governance':summary},f,indent=2,default=str)
                print('PASS: actual governed operational Quartz execution:',row['run'],'candidates:',e['totalElements'],flush=True)
                return
            time.sleep(4)
        raise RuntimeError('No successful governed operational occurrence within acceptance window; see '+str(LOG))
    finally:
        if changed:
            result=sql(f"UPDATE execution_schedule SET interval_seconds={interval},version=version+2 WHERE id={sid} AND version={version+1} AND interval_seconds=60; SELECT ROW_COUNT();",'ai_employee_db')
            require(result=='1','Schedule restoration conflict: concurrent configuration change; original interval was '+str(interval))
            print('PASS: original operational interval restored:',interval,'seconds',flush=True)


def with_admin(action):
    password=getpass.getpass('MySQL root password (local governance deployment): ')
    with tempfile.TemporaryDirectory(prefix='rollingstone-observer-') as temp:
        cnf=Path(temp)/'root.cnf';config(cnf,password)
        def sql(statement,db=None): return mysql(cnf,'root',statement,db=db,redactions=(password,))
        return action(sql)


def install(replace):
    from dotenv import dotenv_values
    require((Path.home()/'.rollingstone/ai-employee-runtime.json').is_file(),'Existing Step 107 runtime credentials missing')
    require(dotenv_values(ROOT/'.env').get('ROLLINGSTONE_AI_CLIENT_SECRET'),'Existing Alex .env secret missing; launchd does not inherit shell-only secrets')
    require(http('http://127.0.0.1:8085','GET','/actuator/health')[0]==200,'Original AI Employee service unavailable')
    old=find_old_workers()
    if old and not replace: raise RuntimeError('Old read-only worker is running. Use install --replace-existing to authorize its verified replacement')
    require(not(old and running()),'Two workers already present; stop duplicate worker before installation')
    def deploy(sql):
        require(sql("SELECT COUNT(*) FROM v_employee_schedule WHERE employee_code='AI-EMP-001' AND configured_enabled=1",'ai_employee_db')=='1','Expected one operational responsibility')
        require(sql("SELECT COUNT(*) FROM v_employee_schedule WHERE employee_code='AI-EMP-001' AND configured_enabled=1 AND responsibility_code='SHORTAGE_MONITOR' AND execution_mode='OBSERVE'",'ai_employee_db')=='1','Only existing shortage observation can be deployed')
        sid,interval,version=map(int,sql("SELECT id,interval_seconds,version FROM execution_schedule WHERE schedule_code='ALEX-SHORTAGE_MONITOR' AND schedule_type='INTERVAL'",'ai_employee_db').split('\t'))
        cfg=provision(sql);write_plist()
        # No live procurement migration, OAuth permission expansion or Java restart.
        baseline=int(sql('SELECT COALESCE(MAX(id),0) FROM execution_run','ai_employee_db'))
        was_running=running();stopped_old=False;bootstrapped=False
        try:
            if old:
                stop_verified_workers(old);stopped_old=True
            if not was_running:
                launchctl('bootstrap',DOMAIN,str(PLIST));bootstrapped=True
            validate_operational(sql,cfg,sid,interval,version,baseline)
        except BaseException:
            if bootstrapped: launchctl('bootout',TARGET,check=False)
            if stopped_old and not running() and not find_old_workers():
                # Recover the previous read-only worker, not a new transaction process.
                with (HOME/'rollback-observer.log').open('a') as log:
                    child=subprocess.Popen([sys.executable,'-u',str(ROOT/'alex_autonomous_worker.py')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                print('Previous read-only observer restarted after failed deployment; PID',child.pid,flush=True)
            raise
        print('PASS: GOVERNED OPERATIONAL OBSERVER DEPLOYED',flush=True)
        print('launchd label:',LABEL,'| log:',LOG,flush=True)
    return with_admin(deploy)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('operation',choices=('install','status','stop','suspend','resume'));p.add_argument('--replace-existing',action='store_true');a=p.parse_args()
    require(platform.system()=='Darwin','Operational launchd deployment requires macOS')
    HOME.mkdir(mode=0o700,parents=True,exist_ok=True);os.chmod(HOME,0o700)
    if a.operation=='install':install(a.replace_existing)
    elif a.operation=='stop':
        if running():launchctl('bootout',TARGET)
        print('Observer stopped; durable governance evidence retained.')
    elif a.operation in ('suspend','resume'):
        read_config()
        with_admin(lambda sql:sql("UPDATE governance_runtime_policy SET enabled="+('0' if a.operation=='suspend' else '1')+",policy_version=policy_version+1 WHERE employee_code='AI-EMP-001'",DB))
        print('Observer policy:',a.operation,'; already-dispatched observation cannot be recalled.')
    else:
        print('Launch agent loaded:',running(),'| log:',LOG)
        c=connector(read_config())()
        try:
            cur=c.cursor(dictionary=True);cur.execute('SELECT run_id,correlation_id,started_day,state FROM governance_runtime_run ORDER BY started_day DESC,run_id LIMIT 20');print(json.dumps(cur.fetchall(),indent=2,default=str));cur.close()
        finally:c.close()

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as exc:
        # Do not expose connector errors containing credentials.
        print('FAIL:',str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__,file=sys.stderr);sys.exit(1)
