# Step 103 — Alex multi-domain orchestration

Additive CLI implementation. Extract into rollingstone-python-foundation. Existing alex_agent.py, alex_web.py and all foundation modules remain untouched. Use the existing .venv and .env (no secrets included).

```sh
python -m unittest -v test_alex_multi_domain
python alex_multi_domain.py --validate
```

The live validation discovers the 39 allowlisted tools across four audience-specific MCP connections, probes one read-only tool per domain, verifies local denial of an unregistered write tool, then requests a live Claude analysis that must successfully invoke tools in all four domains. Output includes an execution summary and correlation ID; audit is written to audit/alex-multi-domain-http-audit.jsonl. The probe calls are additional to the reported reasoning-loop tool count. To run custom questions use `python alex_multi_domain.py --question '...'`.

Scope: read-only, native Claude tool calling. No Flask changes, no new dependencies, no IAM provisioning or database migrations. Limits are 8 LLM rounds, 20 reasoning-loop tool calls, 100,000 characters per tool result and 300,000 cumulative characters. These are not monetary or wall-clock enforcement. All four servers must be reachable; failures abort the run rather than silently dropping domains. Tokens are acquired per domain and held for the run; long runs may encounter expiry. The model's recommendations are not deterministic business calculations; cross-domain reconciliation and numerical accuracy must be checked in business scenario validation. Existing known audit transport limitations remain unchanged. Supplier tool has no paging input. Other tools support paginated queries. No production readiness claim.

Verification in packaging environment: Python syntax, exact tool allowlists checked against uploaded server source, offline registry/reasoning tests run with external imports stubbed. Live SDK integration requires the user's local environment.
