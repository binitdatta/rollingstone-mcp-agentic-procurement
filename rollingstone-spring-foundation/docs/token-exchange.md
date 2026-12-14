# Token exchange smoke test (local Keycloak)

Set AI_CLIENT_SECRET and SUPPLIER_MCP_SECRET from your local realm, without committing them. Requires curl and jq. Use a local test environment only; use HTTPS in deployed environments.

```bash
set -euo pipefail
TOKEN_URL="${KEYCLOAK_ISSUER:-http://localhost:8180/realms/rollingstone-procurement}/protocol/openid-connect/token"
MCP_TOKEN=$(curl -fsS -X POST "$TOKEN_URL" -u "ai-procurement-employee:${AI_CLIENT_SECRET:?}" --data-urlencode grant_type=client_credentials --data-urlencode scope=access-supplier-mcp | jq -er .access_token)
API_TOKEN=$(curl -fsS -X POST "$TOKEN_URL" -u "supplier-mcp:${SUPPLIER_MCP_SECRET:?}" --data-urlencode grant_type=urn:ietf:params:oauth:grant-type:token-exchange --data-urlencode "subject_token=$MCP_TOKEN" --data-urlencode subject_token_type=urn:ietf:params:oauth:token-type:access_token --data-urlencode audience=supplier-api | jq -er .access_token)
curl -fsS -H "Authorization: Bearer $API_TOKEN" http://localhost:8081/api/v1/suppliers/SUP-001
# Must return 401: wrong audience
curl -sS -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $MCP_TOKEN" http://localhost:8081/api/v1/suppliers/SUP-001
unset MCP_TOKEN API_TOKEN
```

Existing realm uses explicit role mappings and audience mappers. Verify exchange output has supplier-api audience, correct issuer, original subject and supplier.read; if exchange fails, inspect realm scope mappings and Keycloak logs rather than weakening API validation. The snippet uses shell arguments for local testing; avoid shell tracing and use a secret manager in deployment.
