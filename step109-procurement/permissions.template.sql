-- Substitute __DB__ and __ACCOUNT__ only with verified identifiers.
-- No UPDATE on offer/pricing or approval-policy configuration; no DELETE.
GRANT SELECT ON `__DB__`.* TO __ACCOUNT__;
GRANT INSERT, UPDATE (idempotency_key,response_json) ON `__DB__`.procurement_command TO __ACCOUNT__;
GRANT INSERT, UPDATE (product_sku) ON `__DB__`.procurement_write_guard TO __ACCOUNT__;
GRANT INSERT ON `__DB__`.procurement_requisition_source TO __ACCOUNT__;
GRANT INSERT ON `__DB__`.procurement_transaction_audit TO __ACCOUNT__;
GRANT INSERT, UPDATE (status,version,updated_at) ON `__DB__`.purchase_requisition TO __ACCOUNT__;
GRANT INSERT ON `__DB__`.purchase_requisition_line TO __ACCOUNT__;
GRANT INSERT, UPDATE (status,version,updated_at) ON `__DB__`.purchase_order TO __ACCOUNT__;
GRANT INSERT ON `__DB__`.purchase_order_line TO __ACCOUNT__;
GRANT INSERT, UPDATE (status,decided_at) ON `__DB__`.approval_request TO __ACCOUNT__;
GRANT INSERT ON `__DB__`.purchase_order_status_history TO __ACCOUNT__;
GRANT UPDATE (version) ON `__DB__`.procurement_budget TO __ACCOUNT__;
