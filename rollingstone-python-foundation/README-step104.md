# Step 104 — Multi-domain Alex web UI

Run `python alex_multi_web.py` in the existing virtual environment after stopping the old `alex_web.py` on port 5000. Existing Step 103 and foundation files are required. Open http://127.0.0.1:5000. Single-turn, loopback-only, read-only POC; no user login, no production deployment. CSRF protection uses a per-process session key. Each request uses the Step 103 engine and separate domain tokens. Cost remains unknown until pricing is configured. Audit logs are stored in audit/alex-multi-web-http-audit.jsonl.
