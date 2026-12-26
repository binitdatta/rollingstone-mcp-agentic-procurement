#!/bin/bash

stop_service() {
    local port="$1"
    local name="$2"
    local script="$3"
    local pids pid command attempt failed=0

    pids="$(lsof -nP -t -iTCP:"$port" -sTCP:LISTEN | sort -u)"

    if [ -z "$pids" ]; then
        echo "$name: port $port is not listening."
        return 0
    fi

    for pid in $pids; do
        command="$(ps -p "$pid" -o command= 2>/dev/null)" || continue

        case "$command" in
            *[Pp]ython*"$script"*)
                if kill -TERM "$pid" 2>/dev/null; then
                    echo "$name: stopping PID $pid on port $port."
                else
                    echo "$name: unable to stop PID $pid."
                    failed=1
                fi
                ;;
            *)
                echo "$name: PID $pid on port $port is not the expected application; left unchanged."
                failed=1
                ;;
        esac
    done

    if [ "$failed" -ne 0 ]; then
        return 1
    fi

    for attempt in $(seq 1 10); do
        if ! lsof -nP -t -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
            echo "PASS: $name stopped; port $port is free."
            return 0
        fi
        sleep 1
    done

    echo "$name: port $port is still occupied. Inspect the listener."
    return 1
}

command -v lsof >/dev/null 2>&1 || { echo "Missing lsof."; exit 1; }

status=0
stop_service 5000 "Ask Alex" "alex_multi_web.py" || status=1
stop_service 5001 "Governance Dashboard" "governance_dashboard.py" || status=1
exit "$status"
