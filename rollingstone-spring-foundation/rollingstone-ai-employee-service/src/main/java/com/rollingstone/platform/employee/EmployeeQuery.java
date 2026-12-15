package com.rollingstone.platform.employee;

enum EmployeeQuery {
    EMPLOYEES("SELECT e.employee_code,e.display_name,e.job_title,e.department,e.issuer_uri,e.oauth_client_id,e.model_provider,e.model_name,e.status,e.automation_enabled,e.version FROM ai_employee e", "employee_code"),
    RESPONSIBILITIES("SELECT r.responsibility_code,r.name,r.description,r.execution_mode,r.enabled AS definition_enabled,a.enabled AS assignment_enabled,a.max_runtime_seconds,a.max_attempts,a.version FROM ai_employee e JOIN employee_responsibility a ON a.employee_id=e.id JOIN responsibility_definition r ON r.id=a.responsibility_id", "responsibility_code"),
    SCHEDULES("SELECT r.responsibility_code,s.schedule_code,s.schedule_type,s.interval_seconds,s.cron_expression,s.time_zone,s.misfire_policy,s.enabled AS schedule_enabled,s.version,(e.status='ACTIVE' AND e.automation_enabled AND r.enabled AND a.enabled AND s.enabled) AS configured_enabled FROM ai_employee e JOIN employee_responsibility a ON a.employee_id=e.id JOIN responsibility_definition r ON r.id=a.responsibility_id JOIN execution_schedule s ON s.assignment_id=a.id", "schedule_code"),
    POLICIES("SELECT r.responsibility_code,p.policy_version,p.currency,p.quantity_uom,p.status,p.effective_from,t.tier_rank,t.decision,t.max_order_value,t.max_quantity,t.required_approver_role FROM ai_employee e JOIN employee_responsibility a ON a.employee_id=e.id JOIN responsibility_definition r ON r.id=a.responsibility_id JOIN authority_policy p ON p.assignment_id=a.id LEFT JOIN authority_tier t ON t.policy_id=p.id", "responsibility_code,policy_version,tier_rank"),
    LIMITS("SELECT l.max_llm_calls,l.max_tool_calls,l.max_total_tokens,l.max_daily_runs,l.max_cost_per_run_usd,l.max_daily_cost_usd,l.version FROM ai_employee e JOIN employee_execution_limit l ON l.employee_id=e.id", "version"),
    EXECUTIONS("SELECT x.run_code,r.responsibility_code,x.trigger_type,x.scheduled_for,x.correlation_id,x.status,x.attempt_count,x.created_at,x.started_at,x.finished_at,x.error_code,x.version FROM ai_employee e JOIN employee_responsibility a ON a.employee_id=e.id JOIN responsibility_definition r ON r.id=a.responsibility_id JOIN execution_run x ON x.assignment_id=a.id", "created_at DESC,run_code");
    final String sql;
    final String order;
    EmployeeQuery(String sql, String order) { this.sql=sql; this.order=order; }
}
