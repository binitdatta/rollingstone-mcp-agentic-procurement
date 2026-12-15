-- Additive governance ledger. Apply to an explicitly selected database, never DROP.
CREATE TABLE IF NOT EXISTS governance_runtime_policy (
 employee_code VARCHAR(40) PRIMARY KEY, enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
 max_daily_runs BIGINT NOT NULL CHECK(max_daily_runs>=0), max_tool_calls BIGINT NOT NULL CHECK(max_tool_calls>=0),
 max_llm_calls BIGINT NOT NULL CHECK(max_llm_calls>=0), max_tokens BIGINT NOT NULL CHECK(max_tokens>=0),
 max_run_nano_usd BIGINT NOT NULL CHECK(max_run_nano_usd>=0), max_day_nano_usd BIGINT NOT NULL CHECK(max_day_nano_usd>=0),
 policy_version BIGINT NOT NULL CHECK(policy_version>=1)
);
CREATE TABLE IF NOT EXISTS governance_runtime_guard (
 employee_code VARCHAR(40) PRIMARY KEY, FOREIGN KEY(employee_code) REFERENCES governance_runtime_policy(employee_code)
);
CREATE TABLE IF NOT EXISTS governance_runtime_tool (
 employee_code VARCHAR(40) NOT NULL, tool_name VARCHAR(150) NOT NULL, enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
 PRIMARY KEY(employee_code,tool_name), FOREIGN KEY(employee_code) REFERENCES governance_runtime_policy(employee_code)
);
CREATE TABLE IF NOT EXISTS governance_runtime_price (
 model_name VARCHAR(150) PRIMARY KEY, enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), price_version BIGINT NOT NULL CHECK(price_version>=1),
 input_rate BIGINT NOT NULL CHECK(input_rate>=0), output_rate BIGINT NOT NULL CHECK(output_rate>=0),
 cache_write_rate BIGINT NOT NULL CHECK(cache_write_rate>=0), cache_read_rate BIGINT NOT NULL CHECK(cache_read_rate>=0)
);
CREATE TABLE IF NOT EXISTS governance_runtime_run (
 run_id VARCHAR(64) PRIMARY KEY, employee_code VARCHAR(40) NOT NULL, correlation_id VARCHAR(100) NOT NULL,
 started_day VARCHAR(10) NOT NULL, state VARCHAR(16) NOT NULL CHECK(state IN ('RUNNING','SUCCEEDED','FAILED')),
 policy_version BIGINT NOT NULL, FOREIGN KEY(employee_code) REFERENCES governance_runtime_policy(employee_code)
);
CREATE TABLE IF NOT EXISTS governance_runtime_call (
 call_id VARCHAR(64) PRIMARY KEY, run_id VARCHAR(64) NOT NULL, kind VARCHAR(8) NOT NULL CHECK(kind IN ('TOOL','LLM')),
 target VARCHAR(150) NOT NULL, usage_day VARCHAR(10) NOT NULL, state VARCHAR(16) NOT NULL CHECK(state IN ('RESERVED','SUCCEEDED','FAILED','UNCERTAIN','OVERRUN')),
 reserved_tokens BIGINT NOT NULL, reserved_cost BIGINT NOT NULL, actual_tokens BIGINT, actual_cost BIGINT,
 input_ceiling BIGINT NOT NULL, output_ceiling BIGINT NOT NULL, price_version BIGINT, input_rate BIGINT, output_rate BIGINT, cache_write_rate BIGINT, cache_read_rate BIGINT,
 input_tokens BIGINT, output_tokens BIGINT, cache_write_tokens BIGINT, cache_read_tokens BIGINT,
 policy_version BIGINT NOT NULL, FOREIGN KEY(run_id) REFERENCES governance_runtime_run(run_id)
);
CREATE TABLE IF NOT EXISTS governance_runtime_event (
 event_id VARCHAR(64) PRIMARY KEY, employee_code VARCHAR(40) NOT NULL, run_id VARCHAR(64), call_id VARCHAR(64),
 event_type VARCHAR(40) NOT NULL, reason VARCHAR(80) NOT NULL, event_day VARCHAR(10) NOT NULL, event_at VARCHAR(32) NOT NULL
);
CREATE INDEX governance_run_day ON governance_runtime_run(employee_code,started_day);
CREATE INDEX governance_call_run ON governance_runtime_call(run_id,kind,usage_day);
