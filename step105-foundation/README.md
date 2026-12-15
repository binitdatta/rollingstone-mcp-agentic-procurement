# RollingStone Step 105.1 — AI Employee database foundation

Install on the existing MySQL 8.0.16+ server using a database administrator. This is a schema and bootstrap package, not an autonomous worker or management API. No existing schema is altered. All stored times are UTC; schedule timezone is an IANA identifier. Application connections must set UTC explicitly.

Run from repository root (adjust the MySQL administrative username if needed):

    mysql -u root -p < step105-foundation/ai_employee_db.sql
    mysql -u root -p < step105-foundation/ai_employee_seed.sql
    mysql -u root -p < step105-foundation/validate_ai_employee.sql

Expected fresh install: 14 base tables, 2 views, Alex active with automation disabled, 9 disabled responsibility definitions/assignments/schedules, one draft policy with 4 tiers, no runs or actions. Seed is designed not to overwrite existing settings; validation is a fresh-bootstrap check, not a general health check. DDL is not transactional in MySQL; if an installation fails, inspect the error before proceeding. IF NOT EXISTS is not a migration mechanism for future versions.

Ownership: employee_db is operational state; procurement_db owns authoritative approvals and purchasing; ai_governance_db owns audit telemetry. Existing governance employee/schedule records are not modified and must not dispatch jobs. No credentials or bearer tokens belong in this schema.

Policy: example USD and EA limits are drafts only. Future service must validate policy tiers and role mappings, enforce the most restrictive applicable amount/quantity limit, aggregate related purchases, verify eligible suppliers, budget, pricing and current supply, fail closed on missing policy or currency/UOM mismatch, and use authoritative procurement approval. A zero cost limit means unattended paid execution is blocked until explicitly configured. No new Keycloak roles or database accounts are created by this package.

Scheduler/runtime contract: future service must atomically claim runs, renew leases and fence stale workers, enforce state transitions and daily limits, revalidate after approval, persist stable business and idempotency keys, use downstream idempotent writes, and reconcile ambiguous failures before retry. The active business key prevents overlapping pending proposals only if the runtime constructs a consistent canonical key; it is not a full anti-duplicate procurement guarantee. FAILED actions retain the key until reconciled. Checkpoints and outbox payloads must be redacted business data, never secrets or private model reasoning. Application authorization and append-only audit controls remain future work.

Verification: static review and archive integrity only; no MySQL server was available in the generation environment. Run the included validation locally before building the management service.
