# Configure MySQL credentials for the current terminal session
export MYSQL_PWD='localroot'

# 1. Supplier Management
mysql -h 127.0.0.1 -P 3306 -u root < supplier_db.sql &&
mysql -h 127.0.0.1 -P 3306 -u root < supplier_seed_data.sql &&

# 2. Inventory Management
mysql -h 127.0.0.1 -P 3306 -u root < inventory_db.sql &&
mysql -h 127.0.0.1 -P 3306 -u root < inventory_seed_data.sql &&

# 3. Procurement Management
mysql -h 127.0.0.1 -P 3306 -u root < procurement_db.sql &&
mysql -h 127.0.0.1 -P 3306 -u root < procurement_seed_data.sql &&

# 4. Goods Receiving Management
mysql -h 127.0.0.1 -P 3306 -u root < receiving_db.sql &&
mysql -h 127.0.0.1 -P 3306 -u root < receiving_seed_data.sql &&

# 5. AI Governance and Observability
mysql -h 127.0.0.1 -P 3306 -u root < ai_governance_db.sql &&
mysql -h 127.0.0.1 -P 3306 -u root < ai_governance_seed_data.sql &&

# Verify all databases
mysql -h 127.0.0.1 -P 3306 -u root -e "SHOW DATABASES;"

# Verify seeded business records
mysql -h 127.0.0.1 -P 3306 -u root -e "
SELECT 'Suppliers' AS entity, COUNT(*) AS records FROM supplier_db.supplier
UNION ALL
SELECT 'Products', COUNT(*) FROM inventory_db.product
UNION ALL
SELECT 'Warehouses', COUNT(*) FROM inventory_db.warehouse
UNION ALL
SELECT 'Inventory Balances', COUNT(*) FROM inventory_db.inventory_balance
UNION ALL
SELECT 'Inventory Transactions', COUNT(*) FROM inventory_db.inventory_transaction
UNION ALL
SELECT 'Daily Product Demand', COUNT(*) FROM inventory_db.daily_product_demand
UNION ALL
SELECT 'Purchase Orders', COUNT(*) FROM procurement_db.purchase_order
UNION ALL
SELECT 'Inbound Shipments', COUNT(*) FROM receiving_db.inbound_shipment
UNION ALL
SELECT 'AI Executions', COUNT(*) FROM ai_governance_db.ai_execution
UNION ALL
SELECT 'MCP Tool Invocations', COUNT(*) FROM ai_governance_db.mcp_tool_invocation;
"

# Remove password from environment
unset MYSQL_PWD
