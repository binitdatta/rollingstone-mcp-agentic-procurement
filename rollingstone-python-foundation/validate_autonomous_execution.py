"""Live local acceptance test. Requires already-running corrected Java and Inventory MCP.
Temporarily accelerates only Alex's existing OBSERVE schedule, then restores it.
No synthetic runs, no DB writes to execution history, no credential logging.
"""
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parent
SCHEDULE = 'ALEX-SHORTAGE_MONITOR'


def mysql(config, sql):
    result = subprocess.run(['mysql', '--defaults-extra-file='+str(config), '--batch', '--raw', '--skip-column-names', 'ai_employee_db'], input=sql, text=True, capture_output=True, timeout=20)
    if result.returncode:
        raise RuntimeError('MySQL command failed: '+result.stderr.strip()[:1000])
    return result.stdout.strip()


def config_file(folder, user, password):
    p = Path(folder)/user
    escaped = password.replace('\\','\\\\').replace('"','\\"').replace('\n','\\n').replace('\r','\\r')
    fd = os.open(p, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
    with os.fdopen(fd,'w') as f:
        f.write('[client]\nuser='+user+'\npassword="'+escaped+'"\n')
    return p


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify_result(row):
    require(row['status']=='SUCCEEDED', 'Execution failed: '+str(row.get('error')))
    require(row['trigger']=='SCHEDULED' and row['attempts']==1, 'Unexpected trigger or attempt count')
    require(row['outbox']==1 and row['checkpointCount']==1 and row['actions']==0 and row['leaseCleared']==1, 'Outbox, checkpoint, lease or purchase invariant failed')
    e=row['evidence']
    require(isinstance(e,dict) and e.get('tool')=='get_replenishment_candidates', 'Missing inventory MCP evidence')
    require(e.get('llmCalls')==0 and e.get('toolCalls')==1 and e.get('llmCostUsd')==0, 'Unexpected LLM or tool usage')
    items=e.get('items'); total=e.get('totalElements')
    require(isinstance(items,list) and type(total) is int and 0<len(items)<=20 and total>=len(items), 'Expected real nonempty seeded inventory results')
    return e


def main():
    with urllib.request.urlopen('http://127.0.0.1:8085/actuator/health',timeout=5) as response:
        require(json.load(response)['status']=='UP','Java health not UP')
    require((Path.home()/'.rollingstone/ai-employee-runtime.json').is_file(),'Runtime credential file missing')
    with tempfile.TemporaryDirectory(prefix='alex-acceptance-') as folder:
        app=config_file(folder,'rollingstone_ai_employee_app',getpass.getpass('AI Employee database password: '))
        root=config_file(folder,'root',getpass.getpass('MySQL root password (temporary schedule change): '))
        require(mysql(app,"SELECT COUNT(*) FROM v_employee_schedule WHERE employee_code='AI-EMP-001' AND configured_enabled=1;")=='1','Exactly one responsibility must be enabled')
        require(mysql(app,"SELECT COUNT(*) FROM v_employee_schedule WHERE employee_code='AI-EMP-001' AND responsibility_code='SHORTAGE_MONITOR' AND execution_mode='OBSERVE' AND configured_enabled=1;")=='1','SHORTAGE_MONITOR is not eligible')
        schedule=mysql(app,"SELECT id,interval_seconds,version FROM execution_schedule WHERE schedule_code='ALEX-SHORTAGE_MONITOR' AND schedule_type='INTERVAL';").split('\t')
        require(len(schedule)==3,'Expected exactly one interval schedule')
        sid,original,version=map(int,schedule)
        require(original==900,'Expected original 900-second schedule; refusing to change a different configuration')
        baseline=int(mysql(app,'SELECT COALESCE(MAX(id),0) FROM execution_run;'))
        worker=None; changed=False; passed=False
        try:
            worker=subprocess.Popen([sys.executable,'-u',str(ROOT/'alex_autonomous_worker.py')],cwd=ROOT)
            result=mysql(root,f"UPDATE execution_schedule SET interval_seconds=60,version=version+1 WHERE id={sid} AND version={version} AND interval_seconds=900; SELECT ROW_COUNT();")
            require(result=='1','Schedule was changed concurrently; no test schedule installed')
            changed=True
            print('PASS: live service healthy, one eligible OBSERVE responsibility; temporary test interval 60 seconds',flush=True)
            query=f"""SELECT JSON_OBJECT('id',x.id,'run',x.run_code,'correlation',x.correlation_id,'status',x.status,'error',x.error_code,'trigger',x.trigger_type,'attempts',x.attempt_count,'leaseCleared',IF(x.lease_owner IS NULL AND x.lease_expires_at IS NULL,1,0),'outbox',(SELECT COUNT(*) FROM employee_outbox o WHERE o.run_id=x.id AND o.event_type='EMPLOYEE_RUN_QUEUED' AND o.status='PUBLISHED'),'checkpointCount',(SELECT COUNT(*) FROM execution_checkpoint c WHERE c.run_id=x.id),'actions',(SELECT COUNT(*) FROM proposed_action p WHERE p.run_id=x.id),'evidence',(SELECT c.state_data FROM execution_checkpoint c WHERE c.run_id=x.id AND c.checkpoint_type='INVENTORY_OBSERVATION' LIMIT 1)) FROM execution_run x WHERE x.schedule_id={sid} AND x.id>{baseline} ORDER BY x.id LIMIT 1;"""
            deadline=time.monotonic()+240; last=None
            while time.monotonic()<deadline:
                require(worker.poll() is None,'Python worker exited unexpectedly')
                raw=mysql(app,query)
                if raw:
                    row=json.loads(raw)
                    state=(row['run'],row['status'])
                    if state!=last:
                        print('Live execution:',*state,flush=True); last=state
                    if row['status'] in ('SUCCEEDED','FAILED','BLOCKED','CANCELLED'):
                        e=verify_result(row)
                        print(json.dumps({'run':row['run'],'correlation':row['correlation'],'totalCandidates':e['totalElements'],'retrieved':len(e['items']),'sample':e['items'][0],'llmCalls':0,'purchases':0},indent=2),flush=True)
                        passed=True; break
                time.sleep(3)
            require(passed,'No successful new scheduled execution within acceptance deadline')
        finally:
            try:
                if changed:
                    result=mysql(root,f"UPDATE execution_schedule SET interval_seconds=900,version=version+1 WHERE id={sid} AND interval_seconds=60 AND version={version+1}; SELECT ROW_COUNT();")
                    require(result=='1','Automatic restoration conflict; inspect schedule configuration')
                    print('PASS: original 900-second schedule restored',flush=True)
            except BaseException:
                passed=False
                raise
            finally:
                if not passed and worker is not None and worker.poll() is None:
                    worker.terminate(); worker.wait(timeout=15)
        app.unlink()
        root.unlink()
        print('PASS: END-TO-END AUTONOMOUS INVENTORY ACCEPTANCE',flush=True)
        print('Worker remains active. Ctrl+C stops the local worker.',flush=True)
        try:
            return worker.wait()
        except KeyboardInterrupt:
            if worker.poll() is None:
                worker.terminate(); worker.wait(timeout=15)
            return 0


if __name__=='__main__':
    try:
        sys.exit(main())
    except (Exception,KeyboardInterrupt) as exc:
        print('FAIL: '+str(exc),file=sys.stderr,flush=True)
        sys.exit(1)
