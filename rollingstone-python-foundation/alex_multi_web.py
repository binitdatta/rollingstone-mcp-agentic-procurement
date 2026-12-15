import markdown
import bleach
from markupsafe import Markup

from dotenv import load_dotenv
from pathlib import Path

load_dotenv(Path(__file__).resolve().parent / '.env')

import asyncio
import getpass
import os
from uuid import uuid4

from flask import Flask, request, render_template_string, session, abort
import secrets
import hmac

from alex_multi_domain import (
    execute_multi_domain_agent, DEFAULT_QUESTION, DOMAINS,
    CLIENT_ID,
    MODEL,
)

from rollingstone_common.execution_context import (
    ActorType,
    create_execution_context,
    execution_scope,
)

from rollingstone_http.audit_engine import HttpAuditEngine
from rollingstone_http.audited_transport import AuditedHttpClientFactory

from rollingstone_governance.event_publisher import (
    create_default_audit_publisher,
)

from rollingstone_security.oauth2_token_client import OAuth2TokenClient
from rollingstone_llm.anthropic_client import AnthropicClient



def render_markdown(value):

    html = markdown.markdown(
        value or "",
        extensions=["tables", "fenced_code", "sane_lists"],
    )

    allowed_tags = [
        "p", "h1", "h2", "h3", "h4", "h5", "h6",
        "strong", "em", "b", "i",
        "table", "thead", "tbody", "tr", "th", "td",
        "ul", "ol", "li",
        "blockquote", "pre", "code", "hr", "br",
    ]

    cleaned = bleach.clean(
        html,
        tags=allowed_tags,
        attributes={},
        strip=True,
    )

    return Markup(cleaned)


app = Flask(__name__)

app.config["MAX_CONTENT_LENGTH"] = 32768
app.secret_key = secrets.token_bytes(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict")

API_KEY = ""
CLIENT_SECRET = ""

TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>RollingStone AI Procurement Platform</title>
    <style>
        * { box-sizing: border-box; }
        body {
            margin: 0;
            background: #f1f5f9;
            color: #1e293b;
            font-family: Arial, sans-serif;
        }
        header {
            background: #0f172a;
            color: white;
            padding: 26px 6%;
        }
        header h1 { margin: 0; font-size: 25px; }
        header p { color: #94a3b8; margin-bottom: 0; }
        main {
            max-width: 1100px;
            margin: 30px auto;
            padding: 0 20px;
        }
        .card {
            background: white;
            border: 1px solid #e2e8f0;
            border-radius: 12px;
            padding: 24px;
            margin-bottom: 20px;
        }
        .metrics {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
            gap: 16px;
        }
        .metric {
            background: #f8fafc;
            border-radius: 8px;
            padding: 16px;
        }
        .metric strong {
            display: block;
            font-size: 25px;
            color: #1d4ed8;
            margin-top: 8px;
        }
        textarea {
            width: 100%;
            padding: 16px;
            border: 1px solid #cbd5e1;
            border-radius: 8px;
            font: inherit;
            resize: vertical;
        }
        button {
            background: #1d4ed8;
            color: white;
            border: 0;
            padding: 14px 28px;
            border-radius: 8px;
            cursor: pointer;
            font-size: 16px;
            margin-top: 14px;
        }
        .answer {
            overflow-x: auto;
            white-space: normal;
            overflow-wrap: anywhere;
            line-height: 1.7;
        }
        .tag {
            color: #047857;
            background: #ecfdf5;
            border-radius: 6px;
            padding: 6px 10px;
            display: inline-block;
            font-size: 13px;
        }
        .muted { color: #64748b; font-size: 13px; }
        .error { color: #b91c1c; }
        footer {
            text-align: center;
            color: #64748b;
            padding: 20px;
            font-size: 13px;
        }
    
        .answer table {
            width: 100%;
            border-collapse: collapse;
            margin: 20px 0;
            font-size: 14px;
        }
        .answer th {
            background: #0f172a;
            color: white;
            text-align: left;
            padding: 12px;
        }
        .answer td {
            padding: 12px;
            border: 1px solid #e2e8f0;
        }
        .answer tbody tr:nth-child(even) {
            background: #f8fafc;
        }
        .answer h2, .answer h3 {
            color: #1e3a8a;
            margin-top: 26px;
        }
        .answer hr {
            border: 0;
            border-top: 1px solid #e2e8f0;
            margin: 24px 0;
        }
        .answer li {
            margin-bottom: 8px;
        }
        .answer blockquote {
            border-left: 4px solid #2563eb;
            background: #f8fafc;
            padding: 12px 20px;
            margin-left: 0;
        }
        .answer code {
            background: #e2e8f0;
            padding: 2px 5px;
            border-radius: 4px;
        }
        
</style>
</head>
<body>

<header>
    <h1>RollingStone AI Procurement Platform</h1>
    <p>Enterprise Agentic AI | Secured MCP | Claude</p>
</header>

<main>
    <div class="card">
        <span class="tag">AI Employee</span>
        <h2>Alex — Procurement Analyst</h2>
        <p>
            Analyze supplier, inventory, procurement and receiving data using 39 secured read-only tools.
        </p>
        <p class="muted">
            Model: {{ model }} |
            Domains: Supplier · Inventory · Procurement · Receiving |
            Access: Read-only
        </p>
    </div>

    <div class="card">
        <h3>Available business capabilities</h3>
        <div class="metrics">
            {% for domain, config in domains.items() %}
            <div class="metric">{{ domain|title }}<strong>{{ config[1]|length }}</strong><span class="muted">Authorized tools · MCP :{{ config[0] }}</span></div>
            {% endfor %}
        </div>
        <p class="muted">Separate OAuth2 tokens for each domain. No purchasing or approval authority.</p>
    </div>
    <div class="card">
        <h3>Ask Alex</h3>

        <form method="POST"
              onsubmit="this.querySelector('button').disabled=true;
              this.querySelector('button').textContent='Alex is analyzing...';">

            <input type="hidden" name="csrf" value="{{ csrf }}">
            <textarea name="question" rows="4"
                      maxlength="4000"
                      required>{{ question }}</textarea>

            <button type="submit">Ask Alex</button>
        </form>
    </div>

    {% if error %}
    <div class="card error" role="alert">
        {{ error }}
    </div>
    {% endif %}

    {% if answer %}
    <div class="card">
        <h3>Alex's Business Analysis</h3>
        <div class="answer">{{ answer }}</div>
    </div>

    <div class="card">
        <h3>AI Execution Governance</h3>

        <div class="metrics">
            <div class="metric">
                LLM Requests
                <strong>{{ stats.request_count }}</strong>
            </div>
            <div class="metric">
                Input Tokens
                <strong>{{ stats.usage.total_input_tokens }}</strong>
            </div>
            <div class="metric">
                Output Tokens
                <strong>{{ stats.usage.output_tokens }}</strong>
            </div>
            <div class="metric">
                Total Tokens
                <strong>{{ stats.usage.total_tokens }}</strong>
            </div>
            <div class="metric">
                HTTP Audit Events
                <strong>{{ audit_count }}</strong>
            </div>
        </div>

        <div class="metrics" style="margin-top:16px">
            <div class="metric">Tool calls<strong>{{ result.tool_calls }}</strong></div>
            <div class="metric">Domains accessed<strong>{{ result.successful_domains|length }}/4</strong></div>
            <div class="metric">Estimated cost<strong>{% if stats.estimated_total_cost_usd is not none %}${{ stats.estimated_total_cost_usd }}{% else %}Not configured{% endif %}</strong></div>
            <div class="metric">Audit publishing failures<strong>{{ audit_stats.failed_events }}</strong></div>
        </div>
        <h3>Tool execution history</h3>
        <div class="answer" style="overflow-x:auto"><table><thead><tr><th>#</th><th>Domain</th><th>Tool</th><th>Result</th></tr></thead><tbody>
        {% for item in result.tool_history %}<tr><td>{{ loop.index }}</td><td>{{ item.domain or 'Denied' }}</td><td>{{ item.tool }}</td><td>{{ 'Success' if item.success else 'Error / denied' }}</td></tr>{% endfor %}
        </tbody></table></div>
        <p class="muted">Successful domains: {{ result.successful_domains|sort|join(', ') or 'None' }}</p>
        <p class="muted">
            Correlation ID: {{ correlation_id }}
        </p>
        <p class="muted">
            Audit journal: audit/alex-multi-web-http-audit.jsonl
        </p>
    </div>
    {% endif %}
</main>

<footer>
    RollingStone Enterprise Agentic AI |
    OAuth2 | MCP | Spring Boot | MySQL
</footer>

</body>
</html>
"""


@app.route("/", methods=["GET", "POST"])
def index():
    csrf = session.setdefault("csrf", secrets.token_urlsafe(32))
    if request.method == "POST" and not hmac.compare_digest(request.form.get("csrf", "").encode(), csrf.encode()):
        abort(403)

    question = DEFAULT_QUESTION

    answer = None
    error = None
    stats = None
    audit_count = 0
    result = None
    audit_stats = None
    correlation_id = None

    if request.method == "POST":

        question = request.form.get("question", "").strip()

        if not question or len(question) > 4000:

            error = "Enter a valid question of up to 4000 characters."

        else:

            correlation_id = f"alex-multi-web-{uuid4()}"

            publisher = create_default_audit_publisher(
                audit_directory=str(Path(__file__).resolve().parent / "audit"),
                application_name="alex-multi-web",
                console_enabled=False,
                file_enabled=True,
                memory_enabled=True,
                durable_write=True,
                fail_on_error=True,
            )

            engine = HttpAuditEngine(publisher)
            factory = AuditedHttpClientFactory(engine)

            context = create_execution_context(
                actor_name="Alex",
                actor_type=ActorType.AI_EMPLOYEE,
                application_name=CLIENT_ID,
                correlation_id=correlation_id,
            )

            try:

                with execution_scope(context):

                    with OAuth2TokenClient(
                        factory,
                        client_id=CLIENT_ID,
                        client_secret=CLIENT_SECRET,
                    ) as token_client:

                        with AnthropicClient(
                            factory,
                            api_key=API_KEY,
                            model=MODEL,
                            max_tokens=4096,
                        ) as claude:

                            result = asyncio.run(
                                execute_multi_domain_agent(
                                    factory, claude, token_client, question
                                )
                            )

                            stats = claude.get_statistics()

                audit_count = len(
                    publisher.get_sink("memory").get_events()
                )
                audit_stats = publisher.get_statistics()
                if audit_stats.get("failed_events") or audit_stats.get("partially_published_events"):
                    raise RuntimeError("Audit publication failure")
                answer = result.answer

            except Exception as exc:

                app.logger.error(
                    "Agent execution failed: %s | correlation=%s",
                    type(exc).__name__,
                    correlation_id,
                )

                error = (
                    "Alex could not complete the request. "
                    f"Correlation ID: {correlation_id}"
                )

            finally:

                publisher.close()

    return render_template_string(
        TEMPLATE,
        csrf=csrf,
        model=MODEL,
        question=question,
        answer=render_markdown(answer) if answer else None,
        error=error,
        stats=stats,
        audit_count=audit_count,
        result=result,
        domains=DOMAINS,
        audit_stats=audit_stats,
        correlation_id=correlation_id,
    )


if __name__ == "__main__":

    API_KEY = (
        os.environ.get("ANTHROPIC_API_KEY")
        or getpass.getpass("Enter Anthropic API key: ")
    ).strip()

    CLIENT_SECRET = (
        os.environ.get("ROLLINGSTONE_AI_CLIENT_SECRET")
        or getpass.getpass(
            "Enter ai-procurement-employee client secret: "
        )
    ).strip()

    if not API_KEY or not CLIENT_SECRET:
        raise SystemExit("Both credentials are required.")

    print("\nRollingStone AI Procurement Platform")
    print("Open http://127.0.0.1:5000\n")

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False,
        use_reloader=False,
        threaded=False,
    )
