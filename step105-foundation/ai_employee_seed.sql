USE ai_employee_db;
SET time_zone='+00:00';
START TRANSACTION;
INSERT INTO ai_employee(employee_code,display_name,job_title,department,issuer_uri,oauth_client_id,model_provider,model_name,status,automation_enabled)
VALUES('AI-EMP-001','Alex','Autonomous Procurement Specialist','Procurement and Supply Chain','http://localhost:8080/realms/rollingstone-procurement','ai-procurement-employee','Anthropic','claude-sonnet-4-6','ACTIVE',FALSE)
ON DUPLICATE KEY UPDATE employee_code=ai_employee.employee_code;
INSERT INTO responsibility_definition(responsibility_code,name,description,handler_key,execution_mode) VALUES
('SHORTAGE_MONITOR','Inventory shortage monitoring','Identify shortages and report exceptions','shortage_monitor','OBSERVE'),
('REQUISITION_DRAFT','Purchase requisition drafting','Prepare validated replenishment requisitions','requisition_draft','PROPOSE'),
('AUTONOMOUS_PURCHASE','Delegated purchasing','Issue eligible purchases after policy and budget validation','autonomous_purchase','TRANSACT'),
('OVERDUE_PO_MONITOR','Overdue PO monitoring','Identify overdue orders for expediting','overdue_po_monitor','OBSERVE'),
('INBOUND_MONITOR','Inbound shipment monitoring','Identify delivery exceptions','inbound_monitor','OBSERVE'),
('SUPPLIER_RISK','Supplier risk assessment','Assess supplier qualification and risk','supplier_risk','OBSERVE'),
('RECEIVING_EXCEPTION','Receiving discrepancy monitoring','Identify discrepancies for investigation','receiving_exception','OBSERVE'),
('BUDGET_MONITOR','Budget monitoring','Identify budget exceptions','budget_monitor','OBSERVE'),
('DAILY_REPORT','Daily procurement report','Produce a management summary','daily_report','OBSERVE')
ON DUPLICATE KEY UPDATE responsibility_code=responsibility_definition.responsibility_code;
INSERT INTO employee_responsibility(employee_id,responsibility_id,enabled,configuration)
SELECT e.id,r.id,FALSE,JSON_OBJECT('scope','POC','writes_enabled',FALSE) FROM ai_employee e CROSS JOIN responsibility_definition r WHERE e.employee_code='AI-EMP-001' AND r.responsibility_code IN ('SHORTAGE_MONITOR','REQUISITION_DRAFT','AUTONOMOUS_PURCHASE','OVERDUE_PO_MONITOR','INBOUND_MONITOR','SUPPLIER_RISK','RECEIVING_EXCEPTION','BUDGET_MONITOR','DAILY_REPORT')
ON DUPLICATE KEY UPDATE employee_id=employee_responsibility.employee_id;
INSERT INTO execution_schedule(assignment_id,schedule_code,schedule_type,interval_seconds,cron_expression,time_zone,enabled)
SELECT a.id,CONCAT('ALEX-',r.responsibility_code),IF(r.responsibility_code='DAILY_REPORT','CRON','INTERVAL'),
CASE r.responsibility_code WHEN 'SHORTAGE_MONITOR' THEN 900 WHEN 'REQUISITION_DRAFT' THEN 1800 WHEN 'AUTONOMOUS_PURCHASE' THEN 1800 WHEN 'OVERDUE_PO_MONITOR' THEN 3600 WHEN 'INBOUND_MONITOR' THEN 1800 WHEN 'SUPPLIER_RISK' THEN 21600 WHEN 'RECEIVING_EXCEPTION' THEN 3600 WHEN 'BUDGET_MONITOR' THEN 7200 ELSE NULL END,
IF(r.responsibility_code='DAILY_REPORT','0 0 7 * * ?',NULL),'America/Chicago',FALSE
FROM employee_responsibility a JOIN ai_employee e ON e.id=a.employee_id JOIN responsibility_definition r ON r.id=a.responsibility_id WHERE e.employee_code='AI-EMP-001' AND r.responsibility_code IN ('SHORTAGE_MONITOR','REQUISITION_DRAFT','AUTONOMOUS_PURCHASE','OVERDUE_PO_MONITOR','INBOUND_MONITOR','SUPPLIER_RISK','RECEIVING_EXCEPTION','BUDGET_MONITOR','DAILY_REPORT')
ON DUPLICATE KEY UPDATE schedule_code=execution_schedule.schedule_code;
INSERT INTO employee_execution_limit(employee_id) SELECT id FROM ai_employee WHERE employee_code='AI-EMP-001' ON DUPLICATE KEY UPDATE employee_id=employee_execution_limit.employee_id;
INSERT INTO authority_policy(assignment_id,policy_version,created_by)
SELECT a.id,1,'bootstrap:step105' FROM employee_responsibility a JOIN ai_employee e ON e.id=a.employee_id JOIN responsibility_definition r ON r.id=a.responsibility_id WHERE e.employee_code='AI-EMP-001' AND r.responsibility_code='AUTONOMOUS_PURCHASE'
ON DUPLICATE KEY UPDATE policy_version=authority_policy.policy_version;
INSERT INTO authority_tier(policy_id,tier_rank,decision,max_order_value,max_quantity,required_approver_role)
SELECT p.id,t.tier_rank,t.decision,t.max_order_value,t.max_quantity,t.required_approver_role
FROM authority_policy p JOIN employee_responsibility a ON a.id=p.assignment_id JOIN ai_employee e ON e.id=a.employee_id JOIN responsibility_definition r ON r.id=a.responsibility_id CROSS JOIN (
 SELECT 1 tier_rank,'AUTONOMOUS' decision,2500 max_order_value,100 max_quantity,NULL required_approver_role UNION ALL
 SELECT 2,'HUMAN_APPROVAL',10000,500,'procurement.manager' UNION ALL
 SELECT 3,'HUMAN_APPROVAL',50000,2000,'procurement.director' UNION ALL
 SELECT 4,'HUMAN_APPROVAL',NULL,NULL,'finance.executive'
) t WHERE e.employee_code='AI-EMP-001' AND r.responsibility_code='AUTONOMOUS_PURCHASE' AND p.policy_version=1 AND p.status='DRAFT'
ON DUPLICATE KEY UPDATE tier_rank=authority_tier.tier_rank;
COMMIT;
