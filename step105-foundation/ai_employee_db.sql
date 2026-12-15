-- RollingStone AI Employee Management Foundation, v1
-- MySQL 8.0.16+. All operational timestamps are UTC.
-- Additive installation: never drops existing objects or resets schedules.
CREATE DATABASE IF NOT EXISTS ai_employee_db CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE ai_employee_db;
SET time_zone = '+00:00';

CREATE TABLE IF NOT EXISTS ai_employee (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 employee_code VARCHAR(40) NOT NULL UNIQUE,
 display_name VARCHAR(100) NOT NULL,
 job_title VARCHAR(150) NOT NULL,
 department VARCHAR(100) NOT NULL,
 issuer_uri VARCHAR(255) NOT NULL,
 oauth_client_id VARCHAR(100) NOT NULL,
 manager_subject VARCHAR(150),
 model_provider VARCHAR(60) NOT NULL,
 model_name VARCHAR(100) NOT NULL,
 status ENUM('ACTIVE','SUSPENDED','DISABLED') NOT NULL DEFAULT 'DISABLED',
 automation_enabled BOOLEAN NOT NULL DEFAULT FALSE,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 version BIGINT UNSIGNED NOT NULL DEFAULT 0,
 UNIQUE(issuer_uri,oauth_client_id),
 CHECK(status='ACTIVE' OR automation_enabled=FALSE)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS responsibility_definition (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 responsibility_code VARCHAR(60) NOT NULL UNIQUE,
 name VARCHAR(150) NOT NULL,
 description VARCHAR(1000) NOT NULL,
 handler_key VARCHAR(100) NOT NULL,
 execution_mode ENUM('OBSERVE','PROPOSE','TRANSACT') NOT NULL,
 enabled BOOLEAN NOT NULL DEFAULT FALSE,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS employee_responsibility (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 employee_id BIGINT UNSIGNED NOT NULL,
 responsibility_id BIGINT UNSIGNED NOT NULL,
 enabled BOOLEAN NOT NULL DEFAULT FALSE,
 configuration JSON NOT NULL,
 max_runtime_seconds INT UNSIGNED NOT NULL DEFAULT 300,
 max_attempts INT UNSIGNED NOT NULL DEFAULT 1,
 version BIGINT UNSIGNED NOT NULL DEFAULT 0,
 UNIQUE(employee_id,responsibility_id),
 FOREIGN KEY(employee_id) REFERENCES ai_employee(id),
 FOREIGN KEY(responsibility_id) REFERENCES responsibility_definition(id),
 CHECK(max_runtime_seconds BETWEEN 1 AND 3600), CHECK(max_attempts BETWEEN 1 AND 5)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS execution_schedule (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 assignment_id BIGINT UNSIGNED NOT NULL,
 schedule_code VARCHAR(60) NOT NULL UNIQUE,
 schedule_type ENUM('INTERVAL','CRON') NOT NULL,
 interval_seconds INT UNSIGNED,
 cron_expression VARCHAR(120),
 time_zone VARCHAR(80) NOT NULL DEFAULT 'UTC',
 misfire_policy ENUM('SKIP','FIRE_ONCE') NOT NULL DEFAULT 'SKIP',
 enabled BOOLEAN NOT NULL DEFAULT FALSE,
 version BIGINT UNSIGNED NOT NULL DEFAULT 0,
 FOREIGN KEY(assignment_id) REFERENCES employee_responsibility(id),
 CHECK((schedule_type='INTERVAL' AND interval_seconds IS NOT NULL AND interval_seconds>=60 AND cron_expression IS NULL) OR (schedule_type='CRON' AND cron_expression IS NOT NULL AND interval_seconds IS NULL)),
 UNIQUE(id,assignment_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS employee_execution_limit (
 employee_id BIGINT UNSIGNED PRIMARY KEY,
 max_llm_calls INT UNSIGNED NOT NULL DEFAULT 8,
 max_tool_calls INT UNSIGNED NOT NULL DEFAULT 20,
 max_total_tokens BIGINT UNSIGNED NOT NULL DEFAULT 60000,
 max_daily_runs INT UNSIGNED NOT NULL DEFAULT 100,
 max_cost_per_run_usd DECIMAL(14,6) NOT NULL DEFAULT 0,
 max_daily_cost_usd DECIMAL(14,6) NOT NULL DEFAULT 0,
 version BIGINT UNSIGNED NOT NULL DEFAULT 0,
 FOREIGN KEY(employee_id) REFERENCES ai_employee(id),
 CHECK(max_llm_calls>0 AND max_tool_calls>0 AND max_total_tokens>0 AND max_daily_runs>0),
 CHECK(max_cost_per_run_usd>=0 AND max_daily_cost_usd>=max_cost_per_run_usd)
) ENGINE=InnoDB;

-- Policy revisions are immutable once activated by the future management service.
CREATE TABLE IF NOT EXISTS authority_policy (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 assignment_id BIGINT UNSIGNED NOT NULL,
 policy_version INT UNSIGNED NOT NULL,
 currency CHAR(3) NOT NULL DEFAULT 'USD',
 quantity_uom VARCHAR(20) NOT NULL DEFAULT 'EA',
 status ENUM('DRAFT','ACTIVE','RETIRED') NOT NULL DEFAULT 'DRAFT',
 active_assignment BIGINT UNSIGNED GENERATED ALWAYS AS (CASE WHEN status='ACTIVE' THEN assignment_id ELSE NULL END) STORED,
 effective_from DATETIME(6),
 created_by VARCHAR(150) NOT NULL,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 UNIQUE(assignment_id,policy_version), UNIQUE(active_assignment), UNIQUE(id,assignment_id),
 FOREIGN KEY(assignment_id) REFERENCES employee_responsibility(id),
 CHECK(status<>'ACTIVE' OR effective_from IS NOT NULL)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS authority_tier (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 policy_id BIGINT UNSIGNED NOT NULL,
 tier_rank INT UNSIGNED NOT NULL,
 decision ENUM('AUTONOMOUS','HUMAN_APPROVAL','BLOCK') NOT NULL,
 max_order_value DECIMAL(18,2),
 max_quantity DECIMAL(18,3),
 required_approver_role VARCHAR(100),
 UNIQUE(policy_id,tier_rank),
 FOREIGN KEY(policy_id) REFERENCES authority_policy(id),
 CHECK(max_order_value IS NULL OR max_order_value>=0),
 CHECK(max_quantity IS NULL OR max_quantity>=0),
 CHECK((decision='HUMAN_APPROVAL' AND required_approver_role IS NOT NULL) OR (decision<>'HUMAN_APPROVAL' AND required_approver_role IS NULL))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS execution_run (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 run_code CHAR(36) NOT NULL UNIQUE,
 assignment_id BIGINT UNSIGNED NOT NULL,
 schedule_id BIGINT UNSIGNED,
 trigger_type ENUM('SCHEDULED','MANUAL','EVENT') NOT NULL,
 scheduled_for DATETIME(6),
 idempotency_key VARCHAR(160) NOT NULL UNIQUE,
 correlation_id VARCHAR(100) NOT NULL,
 status ENUM('QUEUED','RUNNING','AWAITING_APPROVAL','SUCCEEDED','FAILED','BLOCKED','CANCELLED') NOT NULL DEFAULT 'QUEUED',
 active_assignment BIGINT UNSIGNED GENERATED ALWAYS AS (CASE WHEN status IN ('QUEUED','RUNNING') THEN assignment_id ELSE NULL END) STORED,
 attempt_count INT UNSIGNED NOT NULL DEFAULT 0,
 lease_owner VARCHAR(100), lease_expires_at DATETIME(6),
 fencing_token BIGINT UNSIGNED NOT NULL DEFAULT 0,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 started_at DATETIME(6), finished_at DATETIME(6),
 error_code VARCHAR(80), outcome_summary VARCHAR(2000),
 version BIGINT UNSIGNED NOT NULL DEFAULT 0,
 UNIQUE(schedule_id,scheduled_for), UNIQUE(active_assignment), UNIQUE(id,assignment_id),
 FOREIGN KEY(assignment_id) REFERENCES employee_responsibility(id),
 FOREIGN KEY(schedule_id,assignment_id) REFERENCES execution_schedule(id,assignment_id),
 INDEX(status,created_at), INDEX(correlation_id),
 CHECK(trigger_type<>'SCHEDULED' OR (schedule_id IS NOT NULL AND scheduled_for IS NOT NULL)),
 CHECK((lease_owner IS NULL AND lease_expires_at IS NULL) OR (lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL)),
 CHECK(finished_at IS NULL OR (started_at IS NOT NULL AND finished_at>=started_at))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS execution_checkpoint (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 run_id BIGINT UNSIGNED NOT NULL,
 sequence_no INT UNSIGNED NOT NULL,
 checkpoint_type VARCHAR(80) NOT NULL,
 state_data JSON NOT NULL,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 UNIQUE(run_id,sequence_no), FOREIGN KEY(run_id) REFERENCES execution_run(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS proposed_action (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 action_code CHAR(36) NOT NULL UNIQUE,
 run_id BIGINT UNSIGNED NOT NULL,
 assignment_id BIGINT UNSIGNED NOT NULL,
 policy_id BIGINT UNSIGNED,
 action_type VARCHAR(80) NOT NULL,
 business_key VARCHAR(200) NOT NULL,
 idempotency_key VARCHAR(160) NOT NULL UNIQUE,
 warehouse_code VARCHAR(60), sku VARCHAR(80), supplier_code VARCHAR(60),
 quantity DECIMAL(18,3), quantity_uom VARCHAR(20),
 amount DECIMAL(18,2), currency CHAR(3),
 proposal_data JSON NOT NULL,
 evidence_data JSON NOT NULL,
 status ENUM('PROPOSED','VALIDATED','AWAITING_APPROVAL','AUTHORIZED','EXECUTING','EXECUTED','REJECTED','BLOCKED','FAILED','CANCELLED') NOT NULL DEFAULT 'PROPOSED',
 -- One outstanding replenishment intent per business key across runs.
 active_business_key VARCHAR(200) GENERATED ALWAYS AS (CASE WHEN status IN ('PROPOSED','VALIDATED','AWAITING_APPROVAL','AUTHORIZED','EXECUTING','FAILED') THEN business_key ELSE NULL END) STORED,
 external_transaction_ref VARCHAR(100),
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 version BIGINT UNSIGNED NOT NULL DEFAULT 0,
 UNIQUE(action_type,active_business_key),
 FOREIGN KEY(run_id,assignment_id) REFERENCES execution_run(id,assignment_id),
 FOREIGN KEY(policy_id,assignment_id) REFERENCES authority_policy(id,assignment_id),
 CHECK(quantity IS NULL OR quantity>0), CHECK(amount IS NULL OR amount>=0),
 CHECK((quantity IS NULL AND quantity_uom IS NULL) OR (quantity IS NOT NULL AND quantity_uom IS NOT NULL)),
 CHECK((amount IS NULL AND currency IS NULL) OR (amount IS NOT NULL AND currency IS NOT NULL))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS action_policy_evaluation (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 action_id BIGINT UNSIGNED NOT NULL,
 policy_version INT UNSIGNED NOT NULL,
 decision ENUM('ALLOW','REQUIRE_APPROVAL','BLOCK') NOT NULL,
 evaluated_inputs JSON NOT NULL,
 reason_codes JSON NOT NULL,
 evaluated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 FOREIGN KEY(action_id) REFERENCES proposed_action(id), INDEX(action_id,evaluated_at)
) ENGINE=InnoDB;

-- Operational projection only: authoritative approval resides in procurement_db.
CREATE TABLE IF NOT EXISTS approval_tracking (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 action_id BIGINT UNSIGNED NOT NULL,
 owning_service VARCHAR(80) NOT NULL DEFAULT 'procurement-service',
 external_approval_ref VARCHAR(100) NOT NULL,
 status ENUM('PENDING','APPROVED','REJECTED','EXPIRED','CANCELLED') NOT NULL DEFAULT 'PENDING',
 required_role VARCHAR(100) NOT NULL,
 observed_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 UNIQUE(owning_service,external_approval_ref),
 FOREIGN KEY(action_id) REFERENCES proposed_action(id), INDEX(status,observed_at)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS employee_outbox (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 event_code CHAR(36) NOT NULL UNIQUE,
 run_id BIGINT UNSIGNED,
 event_type VARCHAR(80) NOT NULL,
 aggregate_ref VARCHAR(100) NOT NULL,
 payload JSON NOT NULL,
 status ENUM('PENDING','PUBLISHED','FAILED') NOT NULL DEFAULT 'PENDING',
 attempts INT UNSIGNED NOT NULL DEFAULT 0,
 available_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 published_at DATETIME(6),
 FOREIGN KEY(run_id) REFERENCES execution_run(id), INDEX(status,available_at)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS configuration_history (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 entity_type VARCHAR(60) NOT NULL,
 entity_ref VARCHAR(100) NOT NULL,
 operation VARCHAR(40) NOT NULL,
 actor_subject VARCHAR(150) NOT NULL,
 correlation_id VARCHAR(100) NOT NULL,
 before_state JSON, after_state JSON,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 INDEX(entity_type,entity_ref,created_at)
) ENGINE=InnoDB;

CREATE OR REPLACE SQL SECURITY INVOKER VIEW v_employee_schedule AS
 SELECT e.employee_code,e.display_name,e.status,e.automation_enabled,r.responsibility_code,r.execution_mode,
 r.enabled AS definition_enabled,a.enabled AS assignment_enabled,s.schedule_code,s.schedule_type,s.interval_seconds,s.cron_expression,s.time_zone,s.enabled AS schedule_enabled,
 (e.status='ACTIVE' AND e.automation_enabled AND r.enabled AND a.enabled AND s.enabled) AS configured_enabled
 FROM ai_employee e JOIN employee_responsibility a ON a.employee_id=e.id JOIN responsibility_definition r ON r.id=a.responsibility_id JOIN execution_schedule s ON s.assignment_id=a.id;
CREATE OR REPLACE SQL SECURITY INVOKER VIEW v_pending_approval AS
 SELECT e.employee_code,x.run_code,p.action_code,p.business_key,p.quantity,p.amount,p.currency,t.external_approval_ref,t.required_role,t.observed_at
 FROM approval_tracking t JOIN proposed_action p ON p.id=t.action_id JOIN execution_run x ON x.id=p.run_id JOIN employee_responsibility a ON a.id=x.assignment_id JOIN ai_employee e ON e.id=a.employee_id WHERE t.status='PENDING';
