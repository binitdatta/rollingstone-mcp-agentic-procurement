#!/bin/bash
(
set -e
umask 077

cd "${ROLLINGSTONE_HOME:-$HOME/Development/MCP/rollingstone-mcp-agentic-procurement}/rollingstone-python-foundation" ||
    cd "$HOME/Development/OpenSource/rollingstone-mcp-agentic-procurement/rollingstone-python-foundation"

PYTHON="$PWD/.venv/bin/python"
test -x "$PYTHON" || { echo "Missing .venv/bin/python"; exit 1; }

for key in ANTHROPIC_API_KEY ROLLINGSTONE_AI_CLIENT_SECRET; do
    value="$("$PYTHON" -m dotenv get "$key" 2>/dev/null || true)"
    if [ -z "$value" ]; then
        value="$(printenv "$key" || true)"
    fi
    test -n "$value" || { echo "Missing $key in .env or terminal environment"; exit 1; }
    export "$key=$value"
done
unset value

for port in 5000 5001; do
    if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
        echo "Port $port already in use. Inspect the existing listener."
        exit 1
    fi
done

LOGS="$HOME/.rollingstone/logs"
mkdir -p "$LOGS"

nohup "$PYTHON" alex_multi_web.py > "$LOGS/alex-web.log" 2>&1 &
echo "Alex PID: $!"
nohup "$PYTHON" governance_dashboard.py > "$LOGS/governance-dashboard.log" 2>&1 &
echo "Governance dashboard PID: $!"

for port in 5000 5001; do
    ready=0
    for attempt in $(seq 1 30); do
        if curl -fsS --max-time 2 "http://127.0.0.1:$port/" >/dev/null 2>&1; then
            ready=1
            break
        fi
        sleep 1
    done
    [ "$ready" = 1 ] || { echo "Port $port not ready; inspect $LOGS"; exit 1; }
    echo "PASS: http://127.0.0.1:$port/"
done

echo "Alex: http://127.0.0.1:5000/"
echo "Governance dashboard: http://127.0.0.1:5001/"
)
