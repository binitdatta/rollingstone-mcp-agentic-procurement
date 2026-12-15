# Step 113 — Autonomous purchasing integration (isolated acceptance)

Prerequisites: installed and accepted Steps 108–112, including the Step 112 human subject fix, Java 21, Maven, MySQL 8.0.22+ and existing local Keycloak realm, Python venv and MCP dependencies. Leave all operational services and Alex's shortage-monitoring worker running.

## Run

From `rollingstone-python-foundation` in the existing venv:

```
python3 -m unittest -v test_autonomous_purchasing test_procurement_write_tools test_replenishment_engine
python3 -u validate_autonomous_purchasing.py
```

The runner uses a private Java source copy and ephemeral loopback REST/MCP servers, a newly named `procurement_step113_test_*` database, a restricted database account, disposable machine/human clients/users and a dedicated Keycloak scope. It prompts for root/admin credentials; it removes only the explicitly created temporary objects. It saves test evidence to `~/.rollingstone/step113/<run-id>/`.

## Business semantics

- Existing draft, submit, cancel, inbox and human decision routes are retained. No arbitrary client price, risk classification, approver identity or authorization input is added.
- `rollingstone.procurement.issuance.enabled` defaults false and the enabled implementation refuses any database not named `procurement_step113_test_<10 lowercase hex digits>`. Do not enable it on an operational database. The existing Step 110 MCP server accepts issued responses only when `STEP113_ISSUANCE_ENABLED=true` is explicitly set by the isolated runner.
- A submitted draft can issue without a human vote only after all existing offer, duplicate, budget, authority and risk checks pass, the DOA decision is `AUTONOMOUS_ELIGIBLE`, the effective role is `procurement.approve`, the baseline quorum is exactly 1, and exactly one current administrative exemption matches the DOA policy ID/version, baseline approval policy ID, and offer ID/version. Missing/expired grants retain human approval. Higher roles/quorums cannot be waived. The baseline single-approver exemption is an explicit administrative policy decision; no machine vote is created.
- Autonomous issuance is atomic with the procurement command, PO line, budget commitment, immutable DOA evaluation, status history, and a unique append-only issuance outbox record. Human final quorum triggers the same internal `ISSUED` transition after existing approval revalidation; partial quorum never issues. Replays return the original response. No external supplier delivery occurs. Existing approved/cancelled state semantics remain when issuance is disabled.
- While issuance is enabled, any outstanding issued/partially received PO for the same warehouse/SKU blocks a new draft or submission. This conservative rule may also block valid incremental procurement; more precise demand/coverage handling is future work.
- New tables: `procurement_issuance_grant` (administrative control, no application writes) and `procurement_issuance_outbox` (one event per issued PO, insert-only application access). The existing budget view counts `ISSUED` as committed. The application gains only UPDATE on `purchase_order.issued_at` and INSERT on the outbox. No operational migrations are applied by the harness.

## Runtime and scheduling

`alex_purchase_workflow.plan()` consumes the Step 108 report and a trusted, explicitly curated offer mapping (no inference from historical pricing). It blocks reports with any risk/consistency flags, nonpositive quantity, missing estimated budget sufficiency, mismatched SKU/warehouse/UOM or a stale UTC date. The backend remains the authorization authority. It derives stable command keys from an occurrence + warehouse + SKU. `Journal` freezes exact payloads in a single-host SQLite store with FULL synchronous commits and a local file lock. `schedule` stores a due time, `run_due` claims one due occurrence, and `resume` explicitly reconciles an interrupted occurrence using the same keys and frozen inputs. The journal records the draft before submit, and stores the final submitted response before marking the occurrence done. No background retry of unknown/failed writes. A completed pending-approval occurrence means the worker submitted its request, not that human approval has completed. A stale queued assessment blocks further writes and requires manual reconciliation. Date-only freshness is not a production snapshot guarantee.

The acceptance runner uses synthetic inventory/supplier/source observations through the real Step 108 deterministic engine, the SQLite due-time dispatcher, and actual MCP protocol write calls, Keycloak token exchange, Spring REST, MySQL and real test human JWTs. It simulates a lost submission response after remote commit, reopens the journal and verifies same-key replay. It then tests a manager two-vote approval, ungranted submission, blocked source, outstanding issued SKU duplicate protection, financial reconciliation and audit linkage. Expected final budget: $3,000 = $1,600 available + $1,400 committed + $0 reserved. Exactly two internally issued synthetic POs: one $600 autonomous and one $800 human-approved. One cancelled ungranted order; no supplier transmissions.

**Limitations:** This package is not the final live deployment. The SQLite dispatcher is an isolated acceptance adapter, not a replacement for the operational Quartz scheduler. Quartz `AUTONOMOUS_PURCHASE` claim/completion wiring and activation, live four-domain source assessment to approved offer publication, cross-service approval tracking projection, production runtime fencing/recovery and stale-inventory revalidation remain to be integrated before operational enablement (Steps 114–116). No actual purchase order is transmitted to a supplier. No Alex operational privileges are altered. Human password grant is confined to disposable acceptance clients; production human authentication uses Authorization Code + PKCE. Approval policy snapshot semantics are retained; production policy publication/revocation and external outbox delivery are pending. The isolated DB name gate deliberately prevents accidentally enabling this implementation on the current procurement DB.

## Verification

Locally tested in the creation environment: 84 pure Java rule checks (23 procurement, 29 DOA, 20 approval, 12 issuance); 67 Python tests (20 new, 24 bridge regressions, 23 replenishment regressions), Python syntax, runner import and ZIP integrity. Full Spring Boot Maven build, real Keycloak, MySQL and MCP protocol integration must run on the user's local environment. This package does not claim those live checks have already passed.
