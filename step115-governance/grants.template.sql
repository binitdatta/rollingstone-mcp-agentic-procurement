-- Substitute only validated database and account identifiers. Never grant DDL to runtime.
GRANT SELECT ON `__DB__`.governance_runtime_policy TO '__USER__'@'localhost';
GRANT SELECT, UPDATE ON `__DB__`.governance_runtime_guard TO '__USER__'@'localhost';
GRANT SELECT ON `__DB__`.governance_runtime_tool TO '__USER__'@'localhost';
GRANT SELECT ON `__DB__`.governance_runtime_price TO '__USER__'@'localhost';
GRANT SELECT, INSERT, UPDATE (state) ON `__DB__`.governance_runtime_run TO '__USER__'@'localhost';
GRANT SELECT, INSERT, UPDATE (state,actual_tokens,actual_cost,input_tokens,output_tokens,cache_write_tokens,cache_read_tokens) ON `__DB__`.governance_runtime_call TO '__USER__'@'localhost';
GRANT SELECT, INSERT ON `__DB__`.governance_runtime_event TO '__USER__'@'localhost';
