
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

from flask import (
    Flask,
    abort,
    render_template_string,
    request,
)

app = Flask(__name__)

AUDIT_DIRECTORY = Path(__file__).resolve().parent / "audit"

SENSITIVE_KEYS = {
    "authorization", "proxy_authorization", "x_api_key",
    "api_key", "access_token", "refresh_token", "id_token",
    "subject_token", "actor_token", "client_secret",
    "password", "secret", "private_key", "cookie",
    "set_cookie", "client_assertion", "mcp_session_id",
    "session_token", "code_verifier", "credentials",
}


def redact(value):
    if isinstance(value, dict):
        result = {}

        for key, item in value.items():
            normalized = str(key).lower().replace("-", "_")

            if normalized in SENSITIVE_KEYS:
                result[key] = "[REDACTED]"

            elif (
                normalized == "value"
                and str(value.get("name", "")).lower()
                .replace("-", "_") in SENSITIVE_KEYS
            ):
                result[key] = "[REDACTED]"

            else:
                result[key] = redact(item)

        return result

    if isinstance(value, list):
        return [redact(item) for item in value]

    if isinstance(value, str):
        value = re.sub(
            r"(?i)\b(Bearer|Basic)\s+[^\s\"']+",
            r"\1 [REDACTED]",
            value,
        )

        value = re.sub(
            r"\beyJ[\w-]+\.[\w-]+\.[\w-]+\b",
            "[REDACTED JWT]",
            value,
        )

        value = re.sub(
            r"\bsk-[A-Za-z0-9_-]{10,}",
            "[REDACTED API KEY]",
            value,
        )

    return value


def pretty(value):
    return json.dumps(
        redact(value),
        indent=2,
        ensure_ascii=False,
        default=str,
    )


def number(value):
    try:
        result = float(value or 0)
        return result if math.isfinite(result) else 0
    except (ValueError, TypeError):
        return 0


def load_audit_events():
    events = {}
    files = []
    skipped = 0

    if not AUDIT_DIRECTORY.exists():
        return [], files, skipped

    for path in sorted(
        AUDIT_DIRECTORY.glob("*-http-audit.jsonl")
    ):
        if path.is_symlink() or not path.is_file():
            continue

        files.append(path.name)

        try:
            with path.open(encoding="utf-8") as journal:
                for line in journal:
                    if not line.strip():
                        continue

                    try:
                        event = json.loads(line)

                        if not isinstance(event, dict):
                            skipped += 1
                            continue

                        exchange_id = event.get("exchange_id")

                        if not exchange_id:
                            skipped += 1
                            continue

                        event = redact(event)
                        event["_journal"] = path.name

                        events[exchange_id] = event

                    except (ValueError, TypeError):
                        skipped += 1

        except OSError:
            skipped += 1

    return (
        sorted(
            events.values(),
            key=lambda event: event.get("started_at") or "",
            reverse=True,
        ),
        files,
        skipped,
    )


def normalize(event):
    req = event.get("request") or {}
    res = event.get("response") or {}
    llm = event.get("llm") or {}
    mcp = event.get("mcp") or {}

    usage = llm.get("token_usage") or {}
    cost = llm.get("cost") or {}

    input_tokens = int(
        number(usage.get("input_tokens"))
        + number(usage.get("cache_creation_input_tokens"))
        + number(usage.get("cache_read_input_tokens"))
    )

    output_tokens = int(
        number(usage.get("output_tokens"))
    )

    estimated_cost = cost.get("estimated_total_cost")

    if estimated_cost is None:
        estimated_cost = event.get("estimated_cost_usd")

    http_status = res.get("status_code")

    if http_status is None:
        http_status = (
            event.get("attributes") or {}
        ).get("response_status_code")

    return {
        "id": event.get("exchange_id"),
        "execution": event.get("execution_id") or "—",
        "correlation": event.get("correlation_id") or "—",
        "actor": event.get("actor_name") or "Unknown",
        "actor_subject": event.get("actor_subject") or "—",
        "actor_type": event.get("actor_type") or "—",
        "source": event.get("source_application") or "—",
        "target": event.get("target_application") or "—",
        "type": event.get("exchange_type") or "OTHER",
        "status": event.get("status") or "UNKNOWN",
        "method": req.get("method") or "—",
        "url": req.get("url") or "—",
        "http": http_status,
        "duration": round(
            number(event.get("duration_ms")), 3
        ),
        "started": event.get("started_at") or "",
        "completed": event.get("completed_at") or "",
        "model": (
            llm.get("response_model")
            or llm.get("requested_model")
            or "—"
        ),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "tokens": input_tokens + output_tokens,
        "cost": (
            number(estimated_cost)
            if estimated_cost is not None
            else None
        ),
        "rpc_method": mcp.get("method") or "—",
        "tool": mcp.get("tool_name") or "—",
        "journal": event.get("_journal"),
        "raw": event,
    }


def build_metrics(rows):
    llm = [r for r in rows if r["type"] == "LLM"]
    mcp = [r for r in rows if r["type"] == "MCP"]

    successes = sum(
        r["status"] == "SUCCESS" for r in rows
    )

    costed = [
        r["cost"] for r in llm
        if r["cost"] is not None
    ]

    return {
        "executions": len({
            r["correlation"]
            for r in rows
            if r["correlation"] != "—"
        }),
        "exchanges": len(rows),
        "llm_calls": len(llm),
        "mcp_calls": len(mcp),
        "tool_calls": sum(
            r["rpc_method"] == "tools/call"
            for r in mcp
        ),
        "successes": successes,
        "failures": len(rows) - successes,
        "success_rate": (
            round(100 * successes / len(rows), 1)
            if rows else 0
        ),
        "input_tokens": sum(
            r["input_tokens"] for r in llm
        ),
        "output_tokens": sum(
            r["output_tokens"] for r in llm
        ),
        "tokens": sum(r["tokens"] for r in llm),
        "average_latency": round(
            mean(r["duration"] for r in rows), 2
        ) if rows else 0,
        "cost": sum(costed) if costed else None,
        "costed_calls": len(costed),
        "uncosted_calls": len(llm) - len(costed),
    }


def group_executions(rows):
    grouped = defaultdict(list)

    for row in rows:
        key = row["correlation"]

        if key == "—":
            key = row["execution"]

        grouped[key].append(row)

    groups = []

    for key, items in grouped.items():
        metrics = build_metrics(items)

        groups.append({
            "correlation": key,
            "actor": items[0]["actor"],
            "started": min(r["started"] for r in items),
            "exchanges": len(items),
            "llm_calls": metrics["llm_calls"],
            "tool_calls": metrics["tool_calls"],
            "tokens": metrics["tokens"],
            "failures": metrics["failures"],
            "cost": metrics["cost"],
        })

    return sorted(
        groups,
        key=lambda group: group["started"],
        reverse=True,
    )


def distribution(rows, field):
    counter = Counter(r[field] for r in rows)
    total = sum(counter.values())

    return [
        {
            "label": key,
            "count": count,
            "percentage": (
                round(100 * count / total, 1)
                if total else 0
            ),
        }
        for key, count in counter.most_common()
    ]


STYLE = """
* { box-sizing: border-box; }
body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont,
        "Segoe UI", Arial, sans-serif;
    background: #f1f5f9;
    color: #172033;
    font-size: 14px;
}
header {
    background: #0f172a;
    color: white;
    padding: 24px 34px;
}
header h1 { font-size: 23px; margin: 0 0 8px; }
header p { color: #94a3b8; margin: 0; }
nav {
    display: flex;
    flex-wrap: wrap;
    background: white;
    border-bottom: 1px solid #dbe3ed;
    padding: 0 24px;
    gap: 4px;
}
nav a {
    text-decoration: none;
    color: #475569;
    padding: 17px 14px;
    font-weight: 600;
}
nav a.active {
    color: #1d4ed8;
    border-bottom: 3px solid #2563eb;
}
main {
    max-width: 1700px;
    margin: auto;
    padding: 28px;
}
h2 { margin-top: 0; font-size: 21px; }
h3 { font-size: 16px; margin-top: 0; }
.card {
    background: white;
    border: 1px solid #dce4ee;
    border-radius: 11px;
    padding: 21px;
    margin-bottom: 20px;
}
.metrics {
    display: grid;
    grid-template-columns:
        repeat(auto-fit, minmax(165px, 1fr));
    gap: 14px;
    margin-bottom: 22px;
}
.metric {
    background: white;
    padding: 20px;
    border: 1px solid #dce4ee;
    border-radius: 10px;
}
.metric strong {
    display: block;
    font-size: 27px;
    color: #1d4ed8;
    margin-top: 10px;
}
.metric span { color: #64748b; font-size: 12px; }
.columns {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 20px;
}
.scroll { overflow-x: auto; }
table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
}
th {
    background: #0f172a;
    color: white;
    padding: 13px;
    text-align: left;
    white-space: nowrap;
}
td {
    padding: 12px 13px;
    border-bottom: 1px solid #e2e8f0;
    vertical-align: top;
}
tbody tr:nth-child(even) { background: #f8fafc; }
tbody tr:hover { background: #eff6ff; }
a { color: #1d4ed8; }
.small { font-size: 11px; color: #64748b; }
.muted { color: #64748b; }
.good { color: #047857; font-weight: 600; }
.bad { color: #b91c1c; font-weight: 600; }
.tag {
    display: inline-block;
    padding: 5px 8px;
    background: #e2e8f0;
    border-radius: 5px;
    font-size: 11px;
    font-weight: 600;
}
.bar {
    background: #e2e8f0;
    height: 11px;
    border-radius: 6px;
    overflow: hidden;
    margin: 7px 0 16px;
}
.fill {
    background: #2563eb;
    height: 100%;
    border-radius: 6px;
}
.bar-label {
    display: flex;
    justify-content: space-between;
    gap: 15px;
}
form {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
}
input, select, button {
    font: inherit;
    padding: 10px 12px;
    border-radius: 6px;
    border: 1px solid #cbd5e1;
}
input { min-width: 250px; flex: 1; }
button {
    background: #1d4ed8;
    color: white;
    cursor: pointer;
    border-color: #1d4ed8;
}
pre {
    background: #0f172a;
    color: #dbeafe;
    border-radius: 8px;
    padding: 18px;
    overflow: auto;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    font-size: 12px;
    line-height: 1.6;
    max-height: 650px;
}
details {
    margin: 14px 0;
    border: 1px solid #dce4ee;
    border-radius: 8px;
    padding: 14px;
}
summary {
    cursor: pointer;
    font-weight: 600;
    color: #1e3a8a;
}
.notice {
    padding: 14px;
    background: #fff7ed;
    border: 1px solid #fed7aa;
    border-radius: 8px;
    margin-bottom: 20px;
    color: #9a3412;
}
footer {
    padding: 20px;
    text-align: center;
    color: #64748b;
    font-size: 12px;
}
@media(max-width: 900px) {
    .columns { grid-template-columns: 1fr; }
    main { padding: 16px; }
}
"""


DASHBOARD = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport"
          content="width=device-width, initial-scale=1">
    <title>RollingStone AI Governance</title>
    <style>{{ style }}</style>
</head>
<body>

<header>
    <h1>RollingStone AI Governance Platform</h1>
    <p>Enterprise Observability | Security | MCP |
       LLM Intelligence | Cost Governance</p>
</header>

<nav>
    {% for key, label in navigation.items() %}
    <a href="/?view={{ key }}"
       class="{{ 'active' if view == key else '' }}">
        {{ label }}
    </a>
    {% endfor %}
</nav>

<main>

    <h2>{{ navigation[view] }}</h2>

    <p class="muted">
        Live local audit journals ·
        {{ files|length }} files ·
        Last refreshed: {{ now }}
    </p>

    {% if skipped %}
    <div class="notice">
        {{ skipped }} malformed or unreadable journal entries
        were skipped.
    </div>
    {% endif %}

    {% if metrics.uncosted_calls %}
    <div class="notice">
        Monetary cost is not recorded for
        {{ metrics.uncosted_calls }} LLM invocation(s).
        Unknown costs are not treated as zero.
    </div>
    {% endif %}

    <div class="metrics">
        {% for label, value in cards %}
        <div class="metric">
            <span>{{ label }}</span>
            <strong>{{ value }}</strong>
        </div>
        {% endfor %}
    </div>

    <div class="card">
        <form method="GET">
            <input type="hidden" name="view" value="{{ view }}">

            <input name="q" value="{{ query }}"
                   placeholder="Correlation ID, actor, service, tool...">

            <select name="status">
                <option value="">All statuses</option>

                {% for s in statuses %}
                <option value="{{ s }}"
                    {{ 'selected' if s == status else '' }}>
                    {{ s }}
                </option>
                {% endfor %}
            </select>

            <button type="submit">Filter</button>

            <a href="/?view={{ view }}">Reset / Refresh</a>
        </form>
    </div>

    {% if view == 'overview' %}
    <div class="columns">

        <div class="card">
            <h3>HTTP Exchange Distribution</h3>

            {% for item in types %}
            <div class="bar-label">
                <strong>{{ item.label }}</strong>
                <span>{{ item.count }} · {{ item.percentage }}%</span>
            </div>

            <div class="bar">
                <div class="fill"
                     style="width:{{ item.percentage }}%"></div>
            </div>
            {% endfor %}
        </div>

        <div class="card">
            <h3>HTTP Outcome Distribution</h3>

            {% for item in outcomes %}
            <div class="bar-label">
                <strong>{{ item.label }}</strong>
                <span>{{ item.count }} · {{ item.percentage }}%</span>
            </div>

            <div class="bar">
                <div class="fill"
                     style="width:{{ item.percentage }}%;
                     background:{{ '#059669' if item.label == 'SUCCESS'
                                    else '#dc2626' }}"></div>
            </div>
            {% endfor %}
        </div>

        <div class="card">
            <h3>LLM Token Consumption</h3>

            <div class="bar-label">
                <strong>Input tokens</strong>
                <span>{{ "{:,}".format(metrics.input_tokens) }}</span>
            </div>

            <div class="bar">
                <div class="fill" style="width:{{ input_percent }}%">
                </div>
            </div>

            <div class="bar-label">
                <strong>Output tokens</strong>
                <span>{{ "{:,}".format(metrics.output_tokens) }}</span>
            </div>

            <div class="bar">
                <div class="fill"
                     style="width:{{ output_percent }}%;
                     background:#0d9488"></div>
            </div>
        </div>

        <div class="card">
            <h3>Target Applications</h3>

            {% for item in targets %}
            <div class="bar-label">
                <strong>{{ item.label }}</strong>
                <span>{{ item.count }}</span>
            </div>

            <div class="bar">
                <div class="fill"
                     style="width:{{ item.percentage }}%"></div>
            </div>
            {% endfor %}
        </div>
    </div>
    {% endif %}

    {% if view in ['overview', 'executions'] %}

    <div class="card">
        <h3>Correlated Execution History</h3>

        <div class="scroll">
        <table>
            <thead>
                <tr>
                    <th>Correlation ID</th>
                    <th>Actor</th>
                    <th>HTTP Exchanges</th>
                    <th>LLM Calls</th>
                    <th>Tool Calls</th>
                    <th>Tokens</th>
                    <th>Non-success</th>
                </tr>
            </thead>

            <tbody>
            {% for group in groups[:100] %}
                <tr>
                    <td>
                        <a href="/?view=exchanges&q={{ group.correlation|urlencode }}">
                            {{ group.correlation }}
                        </a>
                        <div class="small">{{ group.started }}</div>
                    </td>
                    <td>{{ group.actor }}</td>
                    <td>{{ group.exchanges }}</td>
                    <td>{{ group.llm_calls }}</td>
                    <td>{{ group.tool_calls }}</td>
                    <td>{{ "{:,}".format(group.tokens) }}</td>
                    <td class="{{ 'bad' if group.failures else 'good' }}">
                        {{ group.failures }}
                    </td>
                </tr>
            {% else %}
                <tr><td colspan="7">No matching executions.</td></tr>
            {% endfor %}
            </tbody>
        </table>
        </div>
    </div>

    {% endif %}

    {% if view == 'llm' %}
    <div class="card">
        <h3>Model Utilization</h3>

        {% for item in models %}
        <div class="bar-label">
            <strong>{{ item.label }}</strong>
            <span>{{ item.count }} invocation(s)</span>
        </div>

        <div class="bar">
            <div class="fill"
                 style="width:{{ item.percentage }}%"></div>
        </div>
        {% endfor %}
    </div>
    {% endif %}

    <div class="card">
        <h3>HTTP Exchange Journal</h3>

        <p class="muted">
            Showing {{ rows[:200]|length }} of {{ rows|length }}
            matching exchanges.
            Select an exchange to inspect its payloads.
        </p>

        <div class="scroll">
        <table>
            <thead>
                <tr>
                    <th>Started At / UTC</th>
                    <th>Type</th>
                    <th>Target</th>
                    <th>Actor</th>
                    {% if view == 'mcp' %}
                    <th>JSON-RPC Method</th>
                    <th>Tool</th>
                    {% endif %}
                    {% if view == 'llm' %}
                    <th>Model</th>
                    <th>Input</th>
                    <th>Output</th>
                    <th>Cost</th>
                    {% endif %}
                    <th>HTTP</th>
                    <th>Audit Status</th>
                    <th>Duration / ms</th>
                    <th>Details</th>
                </tr>
            </thead>

            <tbody>
            {% for row in rows[:200] %}
                <tr>
                    <td class="small">{{ row.started }}</td>
                    <td><span class="tag">{{ row.type }}</span></td>
                    <td>{{ row.target }}</td>
                    <td>{{ row.actor }}</td>

                    {% if view == 'mcp' %}
                    <td>{{ row.rpc_method }}</td>
                    <td>{{ row.tool }}</td>
                    {% endif %}

                    {% if view == 'llm' %}
                    <td>{{ row.model }}</td>
                    <td>{{ row.input_tokens }}</td>
                    <td>{{ row.output_tokens }}</td>
                    <td>
                        {{ "$%.6f"|format(row.cost)
                           if row.cost is not none else "Unknown" }}
                    </td>
                    {% endif %}

                    <td>{{ row.http if row.http is not none else '—' }}</td>

                    <td class="{{ 'good' if row.status == 'SUCCESS'
                                 else 'bad' }}">
                        {{ row.status }}
                    </td>

                    <td>{{ "%.3f"|format(row.duration) }}</td>

                    <td>
                        <a href="/exchange/{{ row.id|urlencode }}">
                            Inspect
                        </a>
                    </td>
                </tr>

            {% else %}
                <tr><td colspan="14">No matching audit events.</td></tr>
            {% endfor %}
            </tbody>
        </table>
        </div>
    </div>

    <div class="card">
        <h3>Audit Journal Sources</h3>

        {% for file in files %}
        <p>{{ file }}</p>
        {% else %}
        <p>No audit journals found.</p>
        {% endfor %}
    </div>

</main>

<footer>
    RollingStone AI Governance Platform ·
    Local read-only observability · UTC timestamps
</footer>

</body>
</html>
"""


DETAIL = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport"
          content="width=device-width, initial-scale=1">
    <title>HTTP Exchange Inspector</title>
    <style>{{ style }}</style>
</head>
<body>

<header>
    <h1>RollingStone HTTP Exchange Inspector</h1>
    <p>Security · Request/Response · Protocol · AI Usage</p>
</header>

<main>
    <p>
        <a href="/">Dashboard</a> |
        <a href="/?view=exchanges&q={{ row.correlation|urlencode }}">
            View correlated exchanges
        </a>
    </p>

    <div class="card">
        <h2>{{ row.type }} — {{ row.target }}</h2>

        <div class="metrics">
            <div class="metric">
                <span>HTTP Status</span>
                <strong>{{ row.http if row.http is not none else '—' }}</strong>
            </div>

            <div class="metric">
                <span>Duration / ms</span>
                <strong>{{ row.duration }}</strong>
            </div>

            <div class="metric">
                <span>Total LLM Tokens</span>
                <strong>{{ row.tokens }}</strong>
            </div>
        </div>

        <table>
            {% for key, value in metadata.items() %}
            <tr>
                <td><strong>{{ key }}</strong></td>
                <td style="overflow-wrap:anywhere">{{ value }}</td>
            </tr>
            {% endfor %}
        </table>
    </div>

    {% for title, payload in sections %}
    <details {{ 'open' if loop.index <= 2 else '' }}>
        <summary>{{ title }}</summary>
        <pre>{{ payload }}</pre>
    </details>
    {% endfor %}
</main>

<footer>RollingStone AI Governance Platform</footer>

</body>
</html>
"""


NAVIGATION = {
    "overview": "Executive Overview",
    "executions": "Execution History",
    "llm": "LLM Analytics",
    "mcp": "MCP Monitoring",
    "security": "Security Monitoring",
    "exchanges": "HTTP Exchanges",
}


@app.after_request
def security_headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"

    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; "
        "style-src 'unsafe-inline'; "
        "form-action 'self'; "
        "base-uri 'none'; "
        "frame-ancestors 'none'"
    )

    return response


@app.route("/")
def dashboard():
    events, files, skipped = load_audit_events()

    all_rows = [normalize(event) for event in events]

    view = request.args.get("view", "overview")

    if view not in NAVIGATION:
        view = "overview"

    query = request.args.get("q", "").strip()[:200]
    status = request.args.get("status", "").strip()

    rows = all_rows

    if view == "llm":
        rows = [r for r in rows if r["type"] == "LLM"]

    elif view == "mcp":
        rows = [r for r in rows if r["type"] == "MCP"]

    elif view == "security":
        rows = [
            r for r in rows
            if r["type"] in {"OAUTH2", "OIDC"}
            or r["http"] in {401, 403}
        ]

    if query:
        rows = [
            r for r in rows
            if query.lower() in " ".join(
                str(r[key])
                for key in (
                    "correlation", "execution",
                    "actor", "source", "target",
                    "tool", "rpc_method", "id",
                )
            ).lower()
        ]

    if status:
        rows = [r for r in rows if r["status"] == status]

    metrics = build_metrics(rows)

    cost_label = (
        f"${metrics['cost']:.6f}"
        if metrics["cost"] is not None
        else "Unknown"
    )

    cards = [
        ("Correlated Executions", metrics["executions"]),
        ("HTTP Exchanges", metrics["exchanges"]),
        ("LLM Requests", metrics["llm_calls"]),
        ("MCP HTTP Exchanges", metrics["mcp_calls"]),
        ("MCP Tool Calls", metrics["tool_calls"]),
        ("Total Tokens", f"{metrics['tokens']:,}"),
        ("HTTP Success Rate", f"{metrics['success_rate']}%"),
        ("Average Latency", f"{metrics['average_latency']:,.2f} ms"),
        ("Recorded Estimated Cost", cost_label),
    ]

    total = metrics["tokens"]

    return render_template_string(
        DASHBOARD,
        style=STYLE,
        navigation=NAVIGATION,
        view=view,
        query=query,
        status=status,
        statuses=sorted({r["status"] for r in all_rows}),
        metrics=metrics,
        cards=cards,
        rows=rows,
        groups=group_executions(rows),
        types=distribution(rows, "type"),
        outcomes=distribution(rows, "status"),
        targets=distribution(rows, "target"),
        models=distribution(
            [r for r in rows if r["type"] == "LLM"],
            "model",
        ),
        files=files,
        skipped=skipped,
        input_percent=(
            100 * metrics["input_tokens"] / total
            if total else 0
        ),
        output_percent=(
            100 * metrics["output_tokens"] / total
            if total else 0
        ),
        now=datetime.now(timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S UTC"
        ),
    )


@app.route("/exchange/<exchange_id>")
def inspect_exchange(exchange_id):
    events, _, _ = load_audit_events()

    event = next(
        (
            item for item in events
            if item.get("exchange_id") == exchange_id
        ),
        None,
    )

    if event is None:
        abort(404)

    row = normalize(event)

    req = event.get("request") or {}
    res = event.get("response") or {}

    metadata = {
        "Exchange ID": row["id"],
        "Execution ID": row["execution"],
        "Correlation ID": row["correlation"],
        "Actor": row["actor"],
        "Actor Subject": row["actor_subject"],
        "Actor Type": row["actor_type"],
        "Source Application": row["source"],
        "Target Application": row["target"],
        "Method": row["method"],
        "Endpoint": row["url"],
        "Audit Status": row["status"],
        "Started At": row["started"],
        "Completed At": row["completed"],
        "Source Journal": row["journal"],
    }

    sections = [
        ("Request Headers", pretty(req.get("headers"))),
        ("Request Payload", pretty(req.get("body"))),
        ("Response Headers", pretty(res.get("headers"))),
        ("Response Payload", pretty(res.get("body"))),
        ("LLM Invocation and Token Usage", pretty(event.get("llm"))),
        ("MCP Protocol Information", pretty(event.get("mcp"))),
        ("Error Details", pretty(event.get("error"))),
        ("Additional Attributes", pretty(event.get("attributes"))),
        ("Complete Redacted Audit Record", pretty(event)),
    ]

    return render_template_string(
        DETAIL,
        style=STYLE,
        row=row,
        metadata=metadata,
        sections=sections,
    )


if __name__ == "__main__":
    print("RollingStone AI Governance Platform")
    print(f"Audit directory: {AUDIT_DIRECTORY}")
    print("Dashboard: http://127.0.0.1:5001")

    app.run(
        host="127.0.0.1",
        port=5001,
        debug=False,
        use_reloader=False,
    )
