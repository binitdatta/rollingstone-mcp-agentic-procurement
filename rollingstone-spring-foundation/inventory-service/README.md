# Inventory service
Java 21, Spring Boot 3.5.16 via parent, shared platform-starter. Read-only JDBC queries against the existing inventory_db schema. No DDL or seed changes.

From the foundation root: `python3 inventory-service/register_module.py` then `mvn -pl inventory-service -am clean verify`.

Database provisioning (run as MySQL administrator only if inventory_app does not already exist):
```sql
CREATE USER 'inventory_app'@'localhost' IDENTIFIED BY RANDOM PASSWORD;
GRANT SELECT ON inventory_db.* TO 'inventory_app'@'localhost';
SHOW GRANTS FOR 'inventory_app'@'localhost';
```
Save the generated password privately. For an existing account inspect grants and use its existing password; do not silently alter or broaden privileges. Start with DB_PASSWORD supplied securely in the process environment; optional DB_URL, DB_USER, KEYCLOAK_ISSUER, SERVER_PORT. Run `java -jar inventory-service/target/inventory-service-0.1.0-SNAPSHOT.jar` from foundation root. Default issuer port 8080 and API port 8082.

All GET endpoints use `/api/v1`, require `inventory.read` and the configured JWT audience `inventory-api`. Default page 0, size 20 (max 100). Exact warehouseCode and productSku filters where applicable. Inclusive from/to ISO dates for transactions and daily demand only. No stock mutations. Demand summary uses existing view's previous 30 complete calendar days relative to database CURDATE(); missing data remains null in candidate view. Candidates exclude HEALTHY and use existing view's active/enabled filtering, gross quantity rounding and safety/reorder thresholds. Gross replenishment is not a net purchase recommendation; inbound supply, open orders, supplier availability and approvals are not included. No claim of live stock counts until queried. Tests use mocked JWT authentication and an H2 fixture; real MySQL and signed JWT verification must be tested locally. Existing view definers are root; review least-privilege view ownership before production. Audit logs use shared AuditLogger; no separate audit sink added.
