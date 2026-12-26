#!/bin/bash
(
set -e
if [ ! -f alex_replenishment.py ]; then
    cd "${ROLLINGSTONE_HOME:-$HOME/Development/MCP/rollingstone-mcp-agentic-procurement}/rollingstone-python-foundation" ||
        cd "$HOME/Development/OpenSource/rollingstone-mcp-agentic-procurement/rollingstone-python-foundation"
fi

.venv/bin/python -m unittest -q test_replenishment_engine &&
    .venv/bin/python -u alex_replenishment.py --warehouse DC-ATL --sku SKU-10003 --currency USD
)
