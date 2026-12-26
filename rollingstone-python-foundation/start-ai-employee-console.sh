#!/bin/bash
(
set -e
if [ ! -f run_simple_console.py ]; then
    cd "${ROLLINGSTONE_HOME:-$HOME/Development/MCP/rollingstone-mcp-agentic-procurement}/rollingstone-python-foundation" ||
        cd "$HOME/Development/OpenSource/rollingstone-mcp-agentic-procurement/rollingstone-python-foundation"
fi
export JAVA_HOME="$(/usr/libexec/java_home -v 21)"
export PATH="$JAVA_HOME/bin:$PATH"

.venv/bin/python -m unittest -q test_simple_employee_console \
    test_employee_console test_replenishment_engine &&
    .venv/bin/python -u run_simple_console.py
)
