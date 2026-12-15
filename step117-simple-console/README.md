# Step 117 — Simple Guided Operator Interface

Additive alternative to Step 114. Requires installed Steps 108–114 (including the browser origin and human subject corrections). Does not overwrite the classic console or modify Java, operational databases, Keycloak policies, or the running Alex observer. Stop the old *console launcher only* with Ctrl+C before launching the new one; this closes the old temporary lab and starts a fresh lab. Avoid running two temporary provisioning launchers concurrently because their shared realm roles can be cleaned up by either launcher.

From the repository's rollingstone-python-foundation directory with the existing virtual environment activated:

    python3 -m unittest -q test_simple_employee_console test_employee_console test_replenishment_engine
    python3 -u run_simple_console.py

Use the new URL and local operator password printed by the launcher. The default after login is /simple; Advanced console opens the original overview and all original pages. Both interfaces share one isolated procurement database and one purchasing journal. Original run_employee_console.py and employee_console.py remain byte-for-byte unchanged.

## Demonstration

1. Click **Run Alex now — sandbox** once. This runs the seeded A/B/C workflow using existing MCP/REST transactions. Expected: one $600 issued PO, one $800 pending PO, and a rejected prohibited sourcing submission; a blocked draft can remain for inspection. The initial budget is $3,000. No live purchase or supplier transmission occurs.
2. Open **Approval inbox**. As demo Approver 1, approve the displayed request. Switch to demo Approver 2 and approve the same displayed request. Each click uses a distinct real Keycloak subject, with the original backend enforcing quorum and authorization. No passwords, identifiers or idempotency keys need to be typed. Expected budget: $1,600 available, $0 reserved, $1,400 committed.
3. **Live assessment** runs the existing Step 108 live read-only four-domain assessment for a warehouse/SKU. It cannot submit a purchase. **Activity** displays persisted audit events. **Technical evidence** expands JSON only when requested. **Advanced console** offers the original technical interface.

The local operator session explicitly permits selecting disposable human identities for this isolated demonstration. Their generated passwords stay server-side during simple UI operations; the original launcher still prints them for the advanced console. This is not real human SSO or independent human presence; do not deploy this identity-switching design outside the synthetic lab. Each vote has a persisted original command key/payload before dispatch; uncertain decisions can be reconciled with the original action. Definitive errors can also leave a reconciliation entry; use the advanced view to inspect or resolve conflicts. Simple mode limits each test identity to one frozen decision per request; the backend remains authoritative for state transitions. If a stale tab changes identity, the form is rejected. Repeating Run Alex reuses existing intents and skips completed/cancelled cases; the prohibited case is marked blocked only after a definitive 409 and unchanged budget/order snapshots with the trusted BLOCK fixture. A short run is not production validation.

Ctrl+C closes the new launcher, exports state and cleans up its temporary resources. Existing operational services remain running. Evidence is under ~/.rollingstone/step117/. The original advanced-only launcher remains available separately.

Verification: 12 new tests exercise the existing real Python backend/journal with simulated MCP and human API callbacks, including a real local HTTP server, plus 26 classic UI and 23 replenishment regression tests. Actual Keycloak/MySQL/MCP integration and browser rendering require local launch; no claim of live verification in the build container.
