#!/bin/bash

# Step 117 has a dynamic port. Stop its launcher with SIGINT (Ctrl+C),
# not the child Java or MCP services, so the launcher can clean up.
pattern='(^|/)[Pp]ython([0-9.]+)?[[:space:]]+(-u[[:space:]]+)?([^[:space:]]*/)?run_simple_console\.py([[:space:]]|$)'

command -v pgrep >/dev/null 2>&1 || { echo "Missing pgrep."; exit 1; }

pids="$(pgrep -u "$(id -u)" -f "$pattern")"
status=$?
case "$status" in
    0) ;;
    1) echo "AI Employee Console is not running."; exit 0 ;;
    *) echo "Unable to identify the console process."; exit 1 ;;
esac

# Refuse an ambiguous stop; do not interrupt multiple independent sandboxes.
set -- $pids
if [ "$#" -ne 1 ]; then
    echo "Multiple console launchers found: $pids"
    echo "Use Ctrl+C in the correct launcher terminal."
    exit 1
fi

pid="$1"
command="$(ps -p "$pid" -o command= 2>/dev/null)" || {
    echo "Console PID $pid has already exited."
    exit 0
}
if ! printf '%s\n' "$command" | grep -Eq "$pattern"; then
    echo "PID $pid no longer matches the console launcher. No signal sent."
    exit 1
fi

echo "Stopping Step 117 AI Employee Console (PID $pid)..."
if ! kill -INT "$pid"; then
    echo "Unable to send the shutdown signal. Inspect the launcher terminal."
    exit 1
fi

echo "Waiting for the launcher to clean up its temporary services and resources..."
for attempt in $(seq 1 90); do
    if ! kill -0 "$pid" 2>/dev/null; then
        echo "Console launcher has exited."
        echo "Verify the cleanup PASS message in its original terminal."
        exit 0
    fi
    sleep 1
done

echo "Cleanup is still in progress or the launcher did not exit."
echo "Inspect the original launcher terminal. Do not force-kill it."
exit 1
