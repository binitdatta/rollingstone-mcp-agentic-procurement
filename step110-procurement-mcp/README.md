# RollingStone Step 110 — Transactional Procurement MCP Tools

## Scope and safety boundary

This is an additive, isolated acceptance release. It depends on the already accepted Step 109 Java transaction sources, migration/fixture and `validate_procurement_transactions.py`, plus the existing Step 107 Python foundation and `validate_procurement_mcp.py`. It does not replace the running read-only procurement MCP server, enable writes for Alex, modify the live procurement_db, or approve/issue purchase orders. The temporary test environment uses the real Keycloak realm but creates unique clients and one optional access scope, removed on normal completion or handled failure. A hard kill/power failure can leave temporary resources; review the acceptance evidence before cleanup. The test reuses the Step 109 SQL fixture in a uniquely named test database and builds the Java foundation in a private copy. The standalone MCP CLI rejects the known live POC service ports and requires explicit loopback endpoints and credentials; it is intended only for this isolated release.

## New tools (in addition to the existing 13 procurement reads)

| MCP tool | Required realm role (plus procurement.read and access scope) | REST operation |
|---|---|---|
| create_purchase_requisition | procurement.draft | POST /api/v1/procurement/transactions/requisitions |
| submit_purchase_requisition | procurement.submit | POST /api/v1/procurement/transactions/requisitions/{number}/submit |
| cancel_purchase_requisition | procurement.submit | POST /api/v1/procurement/transactions/requisitions/{number}/cancel |

Create takes `offer_code`, `quantity` (strict integer), `required_by` (ISO date), `justification`, `decision_reference`, `idempotency_key`. The latter is a stable caller-owned key of 1–100 ASCII letters/digits/dot/underscore/colon/hyphen. Submit/cancel take `requisition_number` and `idempotency_key`. Example synthetic create:

```json
{"offer_code":"TEST109-A","quantity":60,"required_by":"2026-12-22","justification":"Synthetic acceptance only","decision_reference":"STEP110-EXAMPLE","idempotency_key":"draft-example-1"}
```

The runner chooses a valid required-by date dynamically. The examples do not represent live offers. Server-side approved sourcing sets prices, not the agent. The MCP bridge never performs business calculations or trusts caller-supplied price, identity, approval or budget information. All transaction state and idempotency enforcement is owned by Step 109.

## Identity and result contract

Incoming JWT is validated by the shared RS256 issuer/JWKS validator, exact MCP audience, authorized-party allowlist, `procurement.read` role and dedicated required scope. Each write additionally enforces its tool role before invoking token exchange. The delegated JWT is verified against the API audience and exchange-client allowlist, retains the subject, contains the required operation role, and may contain only the incoming actor's permitted procurement.read/draft/submit roles. A full writer can receive both draft and submit in a delegated token; this version does not issue one narrowly scoped token per individual operation. The API enforces the exchange-client=subject allowlist and business ownership again. All 16 tools are discoverable by an authenticated reader; mutations are denied at invocation. No approve/issue tool exists. The read endpoints are cloned from the existing server to keep the operational module unchanged; a later production integration should consolidate their shared registration.

Tools return a structured dictionary, e.g. `{"success":true,"httpStatus":200,"data":{"status":"DRAFT","authorization":"NOT_AUTHORIZED",...},"correlationId":"..."}`. Business errors are structured results (`success:false`, `httpStatus`, `errorCode`, `outcomeUnknown`, `retryWithSameKey`), not necessarily MCP protocol errors; consumers must inspect success and httpStatus, not just isError. Backend exception bodies are deliberately not forwarded. A network failure or ambiguous backend response does not imply rollback. Reconcile using the original stable idempotency key and unchanged arguments; never silently create a new key. The bridge sends one POST, without automatic retry. A known business conflict can be corrected and retried according to the Step 109 contract. The API's stored response correlation is preserved on idempotent replay; the bridge returns the current request correlation at its outer level.

## Run acceptance

From the project root after extracting this ZIP:

```sh
cd rollingstone-python-foundation
source .venv/bin/activate
python3 -m unittest -v test_procurement_write_tools
python3 -u validate_procurement_mcp_transactions.py
```

The runner uses Step 109's tested private-build/provision/cleanup helpers and SQL fixture. Requires your existing Java 21, Maven, MySQL 8.0.22+, Keycloak, MCP SDK and Python virtualenv. It prompts for MySQL root and Keycloak admin; no secret files or live credentials are changed. It creates six temporary clients (exchange, writer, second owner, reader, draft-only, outsider), a scope, a temporary schema/account, and two loopback processes. It tests anonymous access, audience/scope separation, role intersection, read tool compatibility, tool-role denial, ownership, duplicate and replay conflicts, concurrent budget reservation, pending approval, cancellation, retry and persisted audit correlation. It intentionally retains one draft-only synthetic draft until cleanup; all synthetic reservations are released and no approvals or issued orders exist. Evidence is retained under `~/.rollingstone/step110/<run-id>/`, including acceptance.json, service logs, audit files and (on failure) a traceback. Temporary database and Keycloak resources are removed in the cleanup block. No need to stop or restart existing services. PASS requires assertions and successful cleanup. This is not deployment to the live procurement environment.

## Validation status

24 pure Python bridge tests, syntax compilation of all four Python files, runner helper imports, and static comparison of the original 13 registered read tools passed in the packaging environment. MCP SDK/httpx2, Maven/MySQL/Keycloak are not available in that environment; real protocol and integrated tests are pending execution in your existing local venv. Step 109 Java implementation is unchanged. No claim is made that Step 110 live acceptance has already passed.
