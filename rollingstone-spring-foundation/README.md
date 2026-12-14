# RollingStone Spring Boot enterprise foundation

Java 21, Spring Boot 3.5.16, Maven 3.9+ recommended. The 3.5 line is past OSS support; select a supported release or commercial support before production. This is a local POC starter, not a production-certified framework.

## Modules
- platform-core: typed response and business exception.
- platform-web: correlation filter, RFC 9457 errors, bearer OpenAPI metadata.
- platform-security: stateless JWT, realm-role conversion, method security, fail-fast issuer/audience configuration, 401/403 problem responses. Boot validates JWT signature, issuer, time and audience. Never trust caller-supplied actor IDs.
- platform-observability: Micrometer, Prometheus, OTel tracing, safe business audit log helper.
- platform-persistence: JPA, MySQL connector, auditor provider; explicitly import JpaAuditConfiguration if using Spring Data auditing. Existing SQL owns schema; do not use update/create in deployed services.
- platform-starter: one dependency and shared config resource.
- supplier-reference-service: read-only vertical slice against existing supplier_db, with permission checks and bounded paging.

## Build and run
Place this directory in your monorepo (e.g. backend-services). Run `mvn clean verify` at its root. Import the previously created realm in Keycloak and run supplier_db.sql then supplier_seed_data.sql. Create a least-privilege DB account with SELECT on supplier_db.supplier. Set DB_PASSWORD and optionally DB_USER, DB_URL, KEYCLOAK_ISSUER. Then run `java -jar supplier-reference-service/target/supplier-reference-service-0.1.0-SNAPSHOT.jar`.

Test GET /api/v1/suppliers and /api/v1/suppliers/SUP-001 on port 8081 with a JWT whose audience includes supplier-api and whose realm_access.roles includes supplier.read. Obtain an MCP-audience token with the existing AI employee client and exchange it using the supplier-mcp confidential client; see docs/token-exchange.md. Do not send the MCP token to the API directly.

## Add a service
Create a Maven child depending on platform-starter (same version), add spring-boot-maven-plugin only to executable modules, add a main class under its own package and application.yml importing classpath:rollingstone-platform.yml. Set its DB credentials, issuer and exact API audience; annotate all business entry points with @PreAuthorize and domain-specific permissions. Use transactional services for state changes, enforce business invariants and audit in the same transaction or transactional outbox. Correlation IDs are diagnostic only, not security credentials. MDC here is synchronous servlet only; async propagation is not included.

## Operational notes
Public health endpoints disclose status only; Prometheus/info require a platform.monitor realm role (not in existing realm; configure a monitoring principal and audience before scraping). Swagger endpoints require bearer authentication; use a bearer-capable client to fetch docs, or configure separate OAuth2 UI access later. The service accepts bearer tokens only, not browser cookies; CSRF is disabled for that reason. Configure OTLP collector via OTLP_TRACES_ENDPOINT and sampling via TRACE_SAMPLE_RATE. Avoid capturing request bodies or tokens in logs. The audit logger is diagnostic, not immutable compliance storage. Durable audit integration and governance write APIs are future work. No automatic downstream token relay is provided. Schema migrations are intentionally not duplicated: existing SQL is the baseline, future migrations should be versioned per service.

## Validation
Source and POM files generated; POM XML checked. Maven and network access unavailable in authoring environment, so compilation, tests, MySQL validation and Keycloak exchange have not been executed. MockMvc JWT tests bypass signature/issuer/audience validation; perform live negative tests with expired, wrong audience, wrong issuer and missing role tokens before relying on this framework. No credentials bundled.


CREATE USER IF NOT EXISTS 'supplier_app'@'localhost'
IDENTIFIED BY 'SupplierAppLocal2026!';

GRANT SELECT ON supplier_db.* TO 'supplier_app'@'localhost';

SHOW GRANTS FOR 'supplier_app'@'localhost';

SQL

read -rs "AI_CLIENT_SECRET?Enter AI employee client secret: "
echo

AI_TOKEN=$(curl -sS -X POST \
"http://localhost:8080/realms/rollingstone-procurement/protocol/openid-connect/token" \
--data-urlencode "grant_type=client_credentials" \
--data-urlencode "client_id=ai-procurement-employee" \
--data-urlencode "client_secret=${AI_CLIENT_SECRET}" \
--data-urlencode "scope=access-supplier-mcp" \
| python3 -c 'import sys,json; d=json.load(sys.stdin); print(d["access_token"])')

export AI_TOKEN

# Decode and display the JWT payload
python3 -c '
import os, json, base64
payload = os.environ["AI_TOKEN"].split(".")[1]
payload += "=" * (-len(payload) % 4)
print(json.dumps(json.loads(base64.urlsafe_b64decode(payload)), indent=4))
'

binit.datta@C6NWKQ290Y rollingstone-spring-foundation % >....                                                                                                                                                                            
"http://localhost:8080/realms/rollingstone-procurement/protocol/openid-connect/token" \
--data-urlencode "grant_type=client_credentials" \
--data-urlencode "client_id=ai-procurement-employee" \
--data-urlencode "client_secret=${AI_CLIENT_SECRET}" \
--data-urlencode "scope=access-supplier-mcp" \
| python3 -c 'import sys,json; d=json.load(sys.stdin); print(d["access_token"])')

export AI_TOKEN

# Decode and display the JWT payload
python3 -c '
import os, json, base64
payload = os.environ["AI_TOKEN"].split(".")[1]
payload += "=" * (-len(payload) % 4)
print(json.dumps(json.loads(base64.urlsafe_b64decode(payload)), indent=4))
'
Enter AI employee client secret:
zsh: command not found: #
{
"exp": 1797259965,
"iat": 1797259665,
"jti": "trrtcc:0bb5fd6b-2bba-a232-6a38-b789fb77c9f4",
"iss": "http://localhost:8080/realms/rollingstone-procurement",
"aud": "supplier-mcp",
"sub": "73078de0-aef9-447f-9271-042cfba47592",
"typ": "Bearer",
"azp": "ai-procurement-employee",
"realm_access": {
"roles": [
"procurement.read",
"receiving.read",
"procurement.submit",
"procurement.draft",
"supplier.read",
"inventory.read"
]
},
"scope": "access-supplier-mcp"
}
binit.datta@C6NWKQ290Y rollingstone-spring-foundation % 

read -rs "MCP_CLIENT_SECRET?Enter supplier-mcp client secret: "
echo

TOKEN_ENDPOINT="http://localhost:8080/realms/rollingstone-procurement/protocol/openid-connect/token"

AI_TOKEN=$(curl -sS -X POST "$TOKEN_ENDPOINT" \
--data-urlencode "grant_type=client_credentials" \
--data-urlencode "client_id=ai-procurement-employee" \
--data-urlencode "client_secret=${AI_CLIENT_SECRET}" \
--data-urlencode "scope=access-supplier-mcp" \
| python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])') &&

SUPPLIER_API_TOKEN=$(curl -sS -X POST "$TOKEN_ENDPOINT" \
--data-urlencode "grant_type=urn:ietf:params:oauth:grant-type:token-exchange" \
--data-urlencode "client_id=supplier-mcp" \
--data-urlencode "client_secret=${MCP_CLIENT_SECRET}" \
--data-urlencode "subject_token=${AI_TOKEN}" \
--data-urlencode "subject_token_type=urn:ietf:params:oauth:token-type:access_token" \
--data-urlencode "requested_token_type=urn:ietf:params:oauth:token-type:access_token" \
--data-urlencode "audience=supplier-api" \
| python3 -c 'import sys,json; d=json.load(sys.stdin); print(d["access_token"]) if "access_token" in d else sys.exit(json.dumps(d))') &&

export AI_TOKEN SUPPLIER_API_TOKEN &&

python3 -c '
import os, json, base64
payload = os.environ["SUPPLIER_API_TOKEN"].split(".")[1]
payload += "=" * (-len(payload) % 4)
print(json.dumps(json.loads(base64.urlsafe_b64decode(payload)), indent=4))
'

binit.datta@C6NWKQ290Y rollingstone-spring-foundation % >....                                                                                                                                                                            
--data-urlencode "client_id=supplier-mcp" \
--data-urlencode "client_secret=${MCP_CLIENT_SECRET}" \
--data-urlencode "subject_token=${AI_TOKEN}" \
--data-urlencode "subject_token_type=urn:ietf:params:oauth:token-type:access_token" \
--data-urlencode "requested_token_type=urn:ietf:params:oauth:token-type:access_token" \
--data-urlencode "audience=supplier-api" \
| python3 -c 'import sys,json; d=json.load(sys.stdin); print(d["access_token"]) if "access_token" in d else sys.exit(json.dumps(d))') &&

export AI_TOKEN SUPPLIER_API_TOKEN &&

python3 -c '
import os, json, base64
payload = os.environ["SUPPLIER_API_TOKEN"].split(".")[1]
payload += "=" * (-len(payload) % 4)
print(json.dumps(json.loads(base64.urlsafe_b64decode(payload)), indent=4))
'
Enter supplier-mcp client secret:
{
"exp": 1797260242,
"iat": 1797259942,
"jti": "trrtte:01e9c94a-1517-a9d2-0bc4-b1b1c53eed8b",
"iss": "http://localhost:8080/realms/rollingstone-procurement",
"aud": "supplier-api",
"sub": "73078de0-aef9-447f-9271-042cfba47592",
"typ": "Bearer",
"azp": "supplier-mcp",
"realm_access": {
"roles": [
"supplier.read"
]
},
"scope": ""
}
binit.datta@C6NWKQ290Y rollingstone-spring-foundation % 

binit.datta@C6NWKQ290Y rollingstone-spring-foundation % >....                                                                                                                                                                            
--data-urlencode "client_id=supplier-mcp" \
--data-urlencode "client_secret=${MCP_CLIENT_SECRET}" \
--data-urlencode "subject_token=${AI_TOKEN}" \
--data-urlencode "subject_token_type=urn:ietf:params:oauth:token-type:access_token" \
--data-urlencode "requested_token_type=urn:ietf:params:oauth:token-type:access_token" \
--data-urlencode "audience=supplier-api" \
| python3 -c 'import sys,json; d=json.load(sys.stdin); print(d["access_token"]) if "access_token" in d else sys.exit(json.dumps(d))') &&

export AI_TOKEN SUPPLIER_API_TOKEN &&

python3 -c '
import os, json, base64
payload = os.environ["SUPPLIER_API_TOKEN"].split(".")[1]
payload += "=" * (-len(payload) % 4)
print(json.dumps(json.loads(base64.urlsafe_b64decode(payload)), indent=4))
'
Enter supplier-mcp client secret:
{
"exp": 1797260242,
"iat": 1797259942,
"jti": "trrtte:01e9c94a-1517-a9d2-0bc4-b1b1c53eed8b",
"iss": "http://localhost:8080/realms/rollingstone-procurement",
"aud": "supplier-api",
"sub": "73078de0-aef9-447f-9271-042cfba47592",
"typ": "Bearer",
"azp": "supplier-mcp",
"realm_access": {
"roles": [
"supplier.read"
]
},
"scope": ""
}
binit.datta@C6NWKQ290Y rollingstone-spring-foundation % curl -i \
-H "Authorization: Bearer ${SUPPLIER_API_TOKEN}" \
-H "X-Correlation-ID: alex-supplier-test-001" \
http://localhost:8081/api/v1/suppliers
HTTP/1.1 200
X-Correlation-ID: alex-supplier-test-001
X-Content-Type-Options: nosniff
X-XSS-Protection: 0
Cache-Control: no-cache, no-store, max-age=0, must-revalidate
Pragma: no-cache
Expires: 0
X-Frame-Options: DENY
Content-Type: application/json
Transfer-Encoding: chunked
Date: Mon, 14 Dec 2026 14:53:00 GMT

{"success":true,"data":{"items":[{"supplierCode":"SUP-001","legalName":"Global Industrial Supply","status":"ACTIVE","qualificationStatus":"QUALIFIED","riskLevel":"LOW"},{"supplierCode":"SUP-002","legalName":"Metro Supply Partners","status":"ACTIVE","qualificationStatus":"QUALIFIED","riskLevel":"MEDIUM"},{"supplierCode":"SUP-003","legalName":"Allied Products Group","status":"ACTIVE","qualificationStatus":"QUALIFIED","riskLevel":"MEDIUM"},{"supplierCode":"SUP-004","legalName":"Northstar Packaging","status":"ACTIVE","qualificationStatus":"QUALIFIED","riskLevel":"LOW"},{"supplierCode":"SUP-005","legalName":"Summit Safety Solutions","status":"ACTIVE","qualificationStatus":"QUALIFIED","riskLevel":"LOW"},{"supplierCode":"SUP-006","legalName":"Pacific Warehouse Goods","status":"ACTIVE","qualificationStatus":"QUALIFIED","riskLevel":"MEDIUM"},{"supplierCode":"SUP-007","legalName":"Blue River Industrial","status":"ACTIVE","qualificationStatus":"QUALIFIED","riskLevel":"HIGH"},{"supplierCode":"SUP-008","legalName":"Evergreen Distribution","status":"ACTIVE","qualificationStatus":"CONDITIONAL","riskLevel":"HIGH"},{"supplierCode":"SUP-009","legalName":"Cedar Logistics Supply","status":"ON_HOLD","qualificationStatus":"UNQUALIFIED","riskLevel":"HIGH"},{"supplierCode":"SUP-010","legalName":"Prairie Commercial Products","status":"ACTIVE","qualificationStatus":"QUALIFIED","riskLevel":"LOW"},{"supplierCode":"SUP-011","legalName":"Harbor Packaging Works","status":"INACTIVE","qualificationStatus":"UNQUALIFIED","riskLevel":"HIGH"},{"supplierCode":"SUP-012","legalName":"Atlas Material Solutions","status":"PENDING","qualificationStatus":"UNQUALIFIED","riskLevel":"MEDIUM"}],"page":0,"size":20,"totalElements":12,"totalPages":1},"timestamp":"2026-12-14T14:53:00.148269Z","correlationId":"alex-supplier-test-001"}%                                                   binit.datta@C6NWKQ290Y rollingstone-spring-foundation % 


CREATE USER IF NOT EXISTS 'procurement_app'@'localhost'
IDENTIFIED BY 'localroot';

GRANT SELECT ON procurement_db.* TO 'procurement_app'@'localhost';

SHOW GRANTS FOR 'procurement_app'@'localhost';

CREATE USER 'rollingstone_procurement_app'@'localhost'
IDENTIFIED BY 'localroot';

GRANT SELECT ON procurement_db.*
TO 'rollingstone_procurement_app'@'localhost';

SHOW GRANTS FOR 'rollingstone_procurement_app'@'localhost';

cd /Users/binit.datta/Development/OpenSource/rollingstone-mcp-agentic-procurement/rollingstone-spring-foundation

export DB_USER=rollingstone_procurement_app
export DB_URL=jdbc:mysql://localhost:3306/procurement_db
export KEYCLOAK_ISSUER=http://localhost:8080/realms/rollingstone-procurement
export SERVER_PORT=8083

read -rs "DB_PASSWORD?Enter Procurement database password: "
export DB_PASSWORD
echo

java -jar procurement-service/target/procurement-service-0.1.0-SNAPSHOT.jar

mysql -u root -p -e "
CREATE USER IF NOT EXISTS 'rollingstone_receiving_app'@'localhost' IDENTIFIED BY 'localroot';
GRANT SELECT ON receiving_db.* TO 'rollingstone_receiving_app'@'localhost';
SHOW GRANTS FOR 'rollingstone_receiving_app'@'localhost';
"

cd /Users/binit.datta/Development/OpenSource/rollingstone-mcp-agentic-procurement/rollingstone-spring-foundation

export DB_USER=rollingstone_receiving_app
export DB_URL=jdbc:mysql://localhost:3306/receiving_db
export KEYCLOAK_ISSUER=http://localhost:8080/realms/rollingstone-procurement
export SERVER_PORT=8084

read -rs "DB_PASSWORD?Enter Receiving database password: "
export DB_PASSWORD
echo

java -jar receiving-service/target/receiving-service-0.1.0-SNAPSHOT.jar