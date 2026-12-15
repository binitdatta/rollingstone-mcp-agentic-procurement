USE ai_employee_db;
START TRANSACTION;
UPDATE responsibility_definition SET enabled=1 WHERE responsibility_code='SHORTAGE_MONITOR' AND handler_key='shortage_monitor' AND execution_mode='OBSERVE';
UPDATE ai_employee e SET e.automation_enabled=1,e.version=e.version+1 WHERE e.employee_code='AI-EMP-001' AND e.status='ACTIVE';
UPDATE employee_responsibility a JOIN ai_employee e ON e.id=a.employee_id JOIN responsibility_definition r ON r.id=a.responsibility_id SET a.enabled=1,a.version=a.version+1 WHERE e.employee_code='AI-EMP-001' AND r.responsibility_code='SHORTAGE_MONITOR';
UPDATE execution_schedule s JOIN employee_responsibility a ON a.id=s.assignment_id JOIN ai_employee e ON e.id=a.employee_id JOIN responsibility_definition r ON r.id=a.responsibility_id SET s.enabled=1,s.version=s.version+1 WHERE e.employee_code='AI-EMP-001' AND r.responsibility_code='SHORTAGE_MONITOR';
COMMIT;
