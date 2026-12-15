# Step 109 — Transactional procurement REST APIs

## Scope and acceptance

Additive Java Spring Boot 3.5 / Java 21 changes in `procurement-service`; the existing read APIs and MCP roles are unchanged. The transaction controller/service are disabled unless `rollingstone.procurement.transactions.enabled=true`. This increment supports single-line requisitions, converting a draft to a **PENDING_APPROVAL** PO (with an approval request), reservation via the existing budget availability view, and cancellation of an owned draft or a still-pending PO. It cannot approve, issue, receive, or transmit a PO. Every submission requires human approval, regardless of the amount. An amount-based approval policy snapshot is not AI delegation-of-authority enforcement.

Run the acceptance harness from the existing Python venv. It requires Java 21, Maven, MySQL 8.0.22+ CLI and server, the existing Keycloak realm and roles `procurement.read`, `procurement.draft`, and `procurement.submit`, and the existing `provision_inventory_iam.py` helper. The Java service is compiled in a private temporary copy and started on a free loopback port. The harness creates uniquely named `procurement_step109_test_*` databases, `p109_*` MySQL accounts, and `step109-test-*` Keycloak clients, and cleans them up on normal exit/failure. It does not stop or modify any existing running service or existing Keycloak client, use live `procurement_db`, or change Alex's existing scope. A force-kill, network failure or machine shutdown can interrupt cleanup; inspect the generated `acceptance.json` and the printed names if that happens. Test fixtures must never be run against a real business database.

```bash
python3 -m py_compile validate_procurement_transactions.py
python3 -u validate_procurement_transactions.py
```

The runner executes 23 pure Java assertions, Maven verify (existing suite), then live MySQL/Keycloak/HTTP assertions. A success marker is emitted only after tests and cleanup succeed. Logs, assertion results, synthetic transaction audit and the accepted JAR are retained under `~/.rollingstone/step109/<run>/`. No credentials are written into source files. The temporary MySQL client option files are mode 0600 in a private temporary directory. A short-lived database account is restricted to its test schema.

## API contract

Base: `/api/v1/procurement/transactions`. All commands use an `Idempotency-Key` (ASCII `[A-Za-z0-9._:-]`, 1–100 characters) and a valid JWT with audience `procurement-api`. The required actor allowlist maps the authorized party and immutable JWT subject as `client-id=subject-uuid`, comma-separated. This intentionally supports machine actors only; human interactive workflows and token-exchange write access are later milestones. The allowlist alone does not grant roles. Requisition ownership is the JWT subject, never a caller-supplied user name. All three operations use the same response envelope as current procurement APIs.

| Method/path | Required role | Effect |
|---|---|---|
| POST `/requisitions` | `procurement.draft` | Create one DRAFT requisition and one line. No budget reservation. |
| POST `/requisitions/{number}/submit` | `procurement.submit` | Convert draft; create PENDING_APPROVAL PO, line, approval request, status history and audit. Reserve merchandise budget. |
| POST `/requisitions/{number}/cancel` | `procurement.submit` | Cancel owned Step-109 draft or pending approval order. Close approval and release budget where applicable. |

Draft body has exactly five fields. Example (synthetic acceptance only):

```json
{
  "offerCode": "TEST109-A",
  "quantity": 60,
  "requiredBy": "2026-12-22",
  "justification": "Replenish stock according to reviewed decision evidence",
  "decisionReference": "alex-replenishment-example"
}
```

`requiredBy` must be a current valid ISO date; the acceptance runner generates it dynamically. Submit/cancel take no body. A successful operation returns HTTP 200 with the original command result. A replay of a committed command returns the same result even if a later command changes resource state; use existing read APIs for current state. Reusing a key with a different payload is 409. Different actors and operations have separate idempotency key spaces. Invalid request shape is 400, no token 401, role/allowlist violations 403, missing/unowned requisition 404, and business conflicts 409. Unexpected infrastructure failures are not disguised as business successes. An interrupted or failed transaction does not retain a successful idempotency record. Retry transient failures using the same key.

## Transaction design

- Prices, SKU/UOM, supplier, contract, warehouse, delivery bounds and quantity rules originate from a **DBA/procurement-authorized local sourcing offer**, not a request or historical estimate. The source fingerprint is persisted with the draft; submit locks and rechecks the full source. Step 108 `decisionReference` links evidence, but is not proof of approval. The application may read but not edit offers or approval policies.
- Commands acquire an actor/operation/key row using an insert-or-no-op update. Warehouse/SKU guard rows serialize active draft and pending-order creation, including separate idempotency keys. This catches existing draft/submitted requisitions and draft/pending/approved POs in the same warehouse/SKU; already issued POs belong to the Step 108 inbound supply calculation. It is not a complete anti-splitting or aggregate DOA policy.
- Submission updates the requisition state with a version predicate, then updates the matching budget version to acquire an exclusive budget row lock before calculating available funds from `v_procurement_budget_availability`. `READ_COMMITTED` ensures the waiting competing transaction sees a committed reservation. No separate reservation ledger or mutable available balance is introduced. Cancellation acquires the same budget lock before releasing the pending reservation. State changes and audit inserts roll back together. Budget and SKU writers outside these APIs must follow the same locking protocol.
- Read-only offer and policy rows use MySQL 8.0.22+ `FOR SHARE`, avoiding exclusive locks on tables where the application has no write privilege. The policy selection uses half-open `[min_amount,max_amount)` thresholds and rejects zero or multiple matches. Policies allowing self-approval are rejected. Pending orders never count as inbound supply.
- Exact `BigDecimal` arithmetic with half-up 2-decimal merchandise totals matches the existing generated amount columns. Maximum quantity is 1,000,000 and must meet offer minimum, multiple and maximum; the required date must meet lead time and offer validity. Taxes, freight, foreign exchange and contract ceiling consumption are out of scope.
- This increment is not a globally consistent inventory/supplier snapshot or binding supplier quote system. An enabled offer is a specifically curated procurement input, not an automatic supplier qualification check. Live sourcing publication/revocation and final current supplier/contract, quantity/amount DOA, financial and risk validation are required before any approval/issuance feature. Never promote an estimate from Step 108 directly into the sourcing table.

## Database files and live deployment boundary

`migration.sql` adds five tables; no destructive DDL or data updates. `permissions.template.sql` contains the minimum additional grants for a dedicated writer application account, including column-level update permissions. It does not revoke existing privileges; use a new account rather than a broad account. `acceptance-base.sql` is derived from the original procurement schema, with database creation and USE removed so it can be applied only to a selected temporary database. `acceptance-fixture.sql` is entirely synthetic.

After isolated acceptance, deployment to the existing business database is a separate explicit operation. Apply only `migration.sql` to `procurement_db`, grant the template to a dedicated writer account, provision a dedicated client with the above roles and correct subject/audience, and publish reviewed sourcing offers. Configure the new service instance with `DB_URL`, `DB_USER`, `DB_PASSWORD`, `KEYCLOAK_ISSUER`, `rollingstone.procurement.transactions.enabled=true`, and `rollingstone.procurement.transactions.allowed-actors=<client>=<subject>`. Do not enable the existing read-only MCP client's transaction roles at this stage. The default code is disabled, so a regular rebuild of the existing service does not enable writes. Do not deploy `acceptance-fixture.sql` to the actual procurement database. No live migration, credential expansion, offer publication or transaction is performed by the acceptance runner.
