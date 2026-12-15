# RollingStone Step 114 — local management console and manual purchasing lab

This additive release does not overwrite any prior Python or Java sources, does not alter operational MySQL data, does not change Alex's existing permissions and does not restart any operational service. It reuses the Step 113 isolated infrastructure launcher and the Step 108 deterministic assessment and Step 113 persistent Journal implementations. The new browser console uses a Python standard-library HTTP server and server-rendered HTML/CSS; no new Python/Java dependency, CDN or browser JavaScript is required. This is a single-user loopback POC, not a production administration web application.

## Start

From the existing repo, with all prior milestones installed (including the Step 112 subject mapper fix and Step 113), execute:

```bash
(
set -e
cd /Users/binit.datta/Development/OpenSource/rollingstone-mcp-agentic-procurement
unzip -o ~/Downloads/rollingstone-step114-management-console.zip
cd rollingstone-python-foundation
source .venv/bin/activate
python3 -m py_compile employee_console.py employee_console_backend.py run_employee_console.py test_employee_console.py
python3 -m unittest -v test_employee_console test_autonomous_purchasing test_procurement_write_tools test_replenishment_engine
python3 -u run_employee_console.py
)
```

Enter MySQL root and Keycloak admin credentials at the prompts (not in the browser). The launcher builds a private Maven copy, provisions a temporary `procurement_step113_test_<random>` database, restricted account, machine clients, human users, and starts private REST and MCP services on dynamic loopback ports. The Step 113 database prefix is required by the existing Java issuance safety guard. The launcher verifies token isolation, all 16 MCP tools, 13 read-only tool results, and every console SQL query before listening. It prints the console URL, a random operator password and disposable human passwords. **Do not paste those passwords into chat or logs; they are for this session only.** Open the exact `http://127.0.0.1:<port>` URL, sign in with the operator password. Keep the launching terminal open. This console never accepts or sends root/admin credentials through HTTP.

## Browser modules

- **Overview:** current synthetic budget from MySQL.
- **Live AI employee:** actual secured read-only GETs at port 8085, using the existing `~/.rollingstone/ai-employee-management.json` credential. The directory, profile, responsibilities, schedules, authority policies, execution limits and recent execution rows are retrieved from the Employee service. If the credential or service is unavailable the page displays that fact; sandbox remains usable. Lists show the first 20 rows.
- **Live assessment:** warehouse/SKU/currency form. Runs the existing Step 108 program against the operational four-domain MCP servers and returns the read-only decision report and evidence filename. Default DC-ATL / SKU-10003 / USD. This does not create a Quartz execution record or trigger a purchase.
- **Manual purchasing lab:** preview a frozen synthetic Step 108 plan, then explicitly execute create + submit via the isolated transactional MCP service. The Java backend remains authoritative for price, authority, risk, budget, ownership and issuance. The journal stores the exact intent, draft and submission response, permitting explicit reconciliation with the same keys. One frozen occurrence per scenario per lab session. No auto-retry. Separate cancellation for eligible requisitions.
- **Human approvals:** choose one disposable identity and enter that user's password to retrieve its role-filtered inbox or explicitly approve/reject/escalate. Actual Keycloak human JWT is sent to the isolated Java service, which enforces role and distinct subject. The test password grant is limited to disposable human users; production OIDC Code + PKCE/MFA is not implemented here. The human decision key is visible; keep the original value and payload for any uncertain replay.
- **Audit & evidence:** actual database rows for transaction audit, authority evaluations, human votes, issuance events and approval notification outbox. Up to 100 recent records per table. No external notification or supplier transmission.

## Manual scenarios

1. Open Manual purchasing lab, pick **A**, Calculate and preview. Confirm 60 EA, $600. Type `SANDBOX` and Execute. Expected internal status `ISSUED` via `AUTONOMOUS_ISSUED`.
2. Select **B**, Calculate and preview. Confirm 80 EA, $800. Execute with `SANDBOX`. Expected `PENDING_APPROVAL`, manager role, two human votes; aggregate 140 units. Note approvalRequestId or find it in current requests.
3. Open Human approvals. Select Approver 1 and enter its password. Load inbox or enter the request ID and APPROVE with comment, confirmation and the supplied idempotency key. Then separately select Approver 2 and enter its password; approve the same ID with its own new key. Expected first vote retains reservation; second issues and commits. Backend rejects duplicate voting. The two human identities are distinct but the local test operator can act as both for demonstration only.
4. Back to Manual purchasing lab, select **C**, preview 10 units, execute. This synthetic source has trusted risk BLOCK in the backend; the Step 108 synthetic assessment itself can propose a quantity, but submission must be rejected. The draft checkpoint remains; cancel it explicitly with `CANCEL` if desired. Expected no reservation or issuance. The preview data is synthetic and separate from the live assessment page.
5. Overview should show $1,600 available, $0 reserved, $1,400 committed, given exactly the successful A/B path. Audit & evidence displays actual records, not a simulated dashboard. Different ordering, rejection or cancellation can lead to different legitimate outcomes.

## Stop and evidence

Ctrl+C in the launcher (not killing the process) stops the HTTP server, exports the final read snapshot and journal evidence, terminates the private Java/MCP processes, deletes explicitly created clients/users/scope/roles, account and temporary database. The terminal's final SESSION_CLOSED status confirms cleanup, not that the operator performed every purchasing scenario. Evidence persists at `~/.rollingstone/step114/<run-id>/` including `console-final-state.json`, `manual-checkpoints.sqlite3`, `manual-command-events.jsonl` if commands occurred, audit/issuance evidence, service logs and `acceptance.json`. Do not share credentials or unreviewed logs. Abrupt kill can leave temporary resources; normal cleanup cannot run on SIGKILL. Restart starts a fresh sandbox rather than resuming an old sandbox database. Journal reconciliation is supported within the active lab session only.

## Verification and boundaries

24 new console tests exercise the actual local HTTP handler and backend adapter with test doubles, including CSRF, host and origin checks, password/session checks, XSS escaping, scenario calculations with the real engine, frozen preview, replay and cancellation using the real journal, path validation and explicit approval credentials. 67 existing Python regression tests passed as well. Full live infrastructure testing is required on the user's Mac; this package does not assert live success in advance.

The proposed production Spring Boot/Thymeleaf OIDC console, live profile/assignment/schedule/authority editing, policy publication, live human approvals, emergency suspension, operational Quartz manual trigger and full live assessment-to-purchase wiring remain outstanding. This release intentionally separates operational read-only observations from the isolated manual purchasing lab. It never promotes live read data into synthetic procurement, and never enables operational purchasing. The local operator login is not Keycloak OIDC; only backend machine tokens and test human JWTs use Keycloak. The server is single-user, bound to loopback, no TLS, no remote access; not for deployment on a shared host.
