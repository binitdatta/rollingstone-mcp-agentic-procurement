USE ai_employee_db;
START TRANSACTION;
UPDATE ai_employee SET automation_enabled=0,version=version+1 WHERE employee_code='AI-EMP-001';
UPDATE execution_schedule SET enabled=0,version=version+1 WHERE schedule_code='ALEX-SHORTAGE_MONITOR';
COMMIT;
