((.venv) ) binit.datta@C6NWKQ290Y rollingstone-python-foundation % >....                                                                                                                                                                 

print("\n========== AI FINANCIAL CONTROLS ===============")
print("Budget Enforcement     :", settings.ai_budget_enforcement_enabled)
print("Max Execution Cost     : $", settings.ai_max_cost_per_execution_usd)
print("Max Daily Cost         : $", settings.ai_max_daily_cost_usd)
print("Max LLM Calls          :", settings.ai_max_llm_calls_per_execution)
print("Max Tool Calls         :", settings.ai_max_tool_calls_per_execution)

print("\n========== OBSERVABILITY ======================")
print("Tracing Enabled        :", settings.tracing_enabled)
print("Trace Sampling         :", settings.trace_sample_rate)
print("OTLP Export Enabled    :", settings.otlp_export_enabled)
print("Correlation Header     :", settings.correlation_header)

print("\nCONFIGURATION VALIDATION SUCCESSFUL\n")
PY

========== APPLICATION CONFIGURATION ==========
Application Name       : rollingstone-python-platform
Application Version    : 0.1.0
Environment            : local

========== KEYCLOAK CONFIGURATION =============
Issuer                 : http://localhost:8080/realms/rollingstone-procurement
Token Endpoint         : http://localhost:8080/realms/rollingstone-procurement/protocol/openid-connect/token
JWKS Endpoint          : http://localhost:8080/realms/rollingstone-procurement/protocol/openid-connect/certs
Discovery Endpoint     : http://localhost:8080/realms/rollingstone-procurement/.well-known/openid-configuration

========== BACKEND SERVICES ===================
Supplier API           : http://localhost:8081
Inventory API          : http://localhost:8082
Procurement API        : http://localhost:8083
Receiving API          : http://localhost:8084
Governance API         : http://localhost:8085

========== MCP SERVERS ========================
Supplier MCP           : http://localhost:9001/mcp
Inventory MCP          : http://localhost:9002/mcp
Procurement MCP        : http://localhost:9003/mcp
Receiving MCP          : http://localhost:9004/mcp

========== AI GOVERNANCE ======================
Governance Enabled     : True
Governance Database    : ai_governance_db
HTTP Audit Enabled     : True
Request Capture        : True
Response Capture       : True
Sensitive Data Redact  : True
LLM Token Auditing     : True
LLM Cost Auditing      : True
MCP Protocol Auditing  : True

========== AI FINANCIAL CONTROLS ===============
Budget Enforcement     : True
Max Execution Cost     : $ 0.50
Max Daily Cost         : $ 10.00
Max LLM Calls          : 20
Max Tool Calls         : 50

========== OBSERVABILITY ======================
Tracing Enabled        : True
Trace Sampling         : 1.0
OTLP Export Enabled    : False
Correlation Header     : X-Correlation-ID

CONFIGURATION VALIDATION SUCCESSFUL

((.venv) ) binit.datta@C6NWKQ290Y rollingstone-python-foundation % 

python - <<'PY'
import json
import asyncio

from rollingstone_common.execution_context import (
    ActorType,
    create_execution_context,
    create_child_execution_context,
    execution_scope,
    get_execution_context,
    get_context_headers,
    get_audit_context,
)

root = create_execution_context(
    actor_subject="73078de0-aef9-447f-9271-042cfba47592",
    actor_name="Alex",
    actor_type=ActorType.AI_EMPLOYEE,
    application_name="ai-procurement-employee",
)

print("\n========== ROOT AI EXECUTION ==========")

with execution_scope(root):

    print(json.dumps(get_audit_context(), indent=4))

    print("\n========== OUTBOUND HTTP HEADERS ======")
    print(json.dumps(get_context_headers(), indent=4))

    child = create_child_execution_context(
        application_name="supplier-mcp"
    )

    with execution_scope(child):

        print("\n========== CHILD MCP EXECUTION ========")
        print(json.dumps(get_audit_context(), indent=4))

        print("\n========== CHILD HTTP HEADERS =========")
        print(json.dumps(get_context_headers(), indent=4))

        assert child.execution_id != root.execution_id
        assert child.parent_execution_id == root.execution_id
        assert child.correlation_id == root.correlation_id
        assert child.actor_subject == root.actor_subject

        print("\nPASS: Unique child execution identity")
        print("PASS: Parent-child execution relationship")
        print("PASS: Correlation ID preservation")
        print("PASS: Original actor identity preservation")

    assert get_execution_context() == root

    print("PASS: Parent context restoration")

assert get_execution_context() is None

print("PASS: Execution context cleanup")


async def simulate_request(name):

    context = create_execution_context(
        actor_name=name,
        actor_type=ActorType.AI_EMPLOYEE,
    )

    with execution_scope(context):

        await asyncio.sleep(0.05)

        active = get_execution_context(required=True)

        assert active.actor_name == name
        assert active.execution_id == context.execution_id

        print(f"PASS: Concurrent context isolation for {name}")

        return active.execution_id


async def validate_concurrency():

    results = await asyncio.gather(
        simulate_request("Alex"),
        simulate_request("Bob"),
        simulate_request("Charlie"),
    )

    assert len(set(results)) == 3
    assert get_execution_context() is None

    print("PASS: Independent concurrent execution identities")


print("\n========== CONCURRENCY VALIDATION =====")

asyncio.run(validate_concurrency())

print("\nEXECUTION CONTEXT VALIDATION SUCCESSFUL\n")
PY

python - <<'PY'
import json
from copy import deepcopy

from rollingstone_http.payload_redactor import (
    payload_redactor as redactor,
    REDACTED,
)

print("\n========== HTTP HEADER REDACTION ==========")

headers = {
    "Authorization": "Bearer simulated-access-token",
    "x-api-key": "YOUR_ANTHROPIC_API_KEY",
    "Content-Type": "application/json",
    "X-Correlation-ID": "alex-test-001",
    "Cookie": "session=simulated-session",
}

safe_headers = redactor.redact_headers(headers)

print(json.dumps(safe_headers, indent=4))

assert safe_headers["Authorization"] == REDACTED
assert safe_headers["x-api-key"] == REDACTED
assert safe_headers["Cookie"] == REDACTED
assert safe_headers["X-Correlation-ID"] == "alex-test-001"

print("PASS: HTTP header redaction")


print("\n========== KEYCLOAK TOKEN EXCHANGE ==========")

form = (
    "grant_type=urn:ietf:params:oauth:grant-type:token-exchange"
    "&client_id=supplier-mcp"
    "&client_secret=simulated-client-secret"
    "&subject_token=simulated-subject-token"
    "&audience=supplier-api"
)

safe_form = redactor.redact_payload(
    form,
    "application/x-www-form-urlencoded",
)

print(json.dumps(safe_form, indent=4))

fields = {
    item["name"]: item["value"]
    for item in safe_form["form_fields"]
}

assert fields["client_secret"] == REDACTED
assert fields["subject_token"] == REDACTED
assert fields["audience"] == "supplier-api"
assert fields["client_id"] == "supplier-mcp"

print("PASS: OAuth2 form redaction")


print("\n========== KEYCLOAK TOKEN RESPONSE ==========")

token_response = {
    "access_token": "simulated-access-token",
    "refresh_token": "simulated-refresh-token",
    "expires_in": 300,
    "token_type": "Bearer",
}

safe_token = redactor.redact_json(token_response)

print(json.dumps(safe_token, indent=4))

assert safe_token["access_token"] == REDACTED
assert safe_token["refresh_token"] == REDACTED
assert safe_token["expires_in"] == 300
assert safe_token["token_type"] == "Bearer"

print("PASS: OAuth2 token response redaction")


print("\n========== NESTED JSON REDACTION ==========")

nested = {
    "supplierCode": "SUP-001",
    "credentials": {
        "password": "simulated-password"
    },
    "items": [
        {
            "productCode": "PROD-001",
            "clientSecret": "simulated-secret"
        },
        {
            "productCode": "PROD-002",
            "apiKey": "simulated-api-key"
        }
    ]
}

safe_nested = redactor.redact_json(nested)

print(json.dumps(safe_nested, indent=4))

assert safe_nested["credentials"] == REDACTED
assert safe_nested["items"][0]["clientSecret"] == REDACTED
assert safe_nested["items"][1]["apiKey"] == REDACTED
assert safe_nested["supplierCode"] == "SUP-001"

print("PASS: Recursive JSON redaction")
print("PASS: CamelCase credential detection")


print("\n========== CLAUDE REQUEST PAYLOAD ==========")

claude_request = {
    "model": "test-claude-model",
    "max_tokens": 4096,
    "messages": [
        {
            "role": "user",
            "content": "Find qualified suppliers with low risk."
        }
    ],
    "tools": [
        {
            "name": "search_suppliers",
            "description": "Search enterprise suppliers",
            "input_schema": {
                "type": "object",
                "properties": {
                    "risk_level": {"type": "string"}
                }
            }
        }
    ]
}

safe_claude = redactor.redact_json(claude_request)

print(json.dumps(safe_claude, indent=4))

assert safe_claude == claude_request

print("PASS: Claude business payload preservation")


print("\n========== CLAUDE RESPONSE PAYLOAD ==========")

claude_response = {
    "id": "msg_test_001",
    "stop_reason": "tool_use",
    "content": [
        {
            "type": "tool_use",
            "id": "toolu_test_001",
            "name": "search_suppliers",
            "input": {
                "risk_level": "LOW"
            }
        }
    ],
    "usage": {
        "input_tokens": 2450,
        "output_tokens": 320,
        "cache_creation_input_tokens": 500,
        "cache_read_input_tokens": 1000
    }
}

safe_claude_response = redactor.redact_json(
    claude_response
)

print(json.dumps(safe_claude_response, indent=4))

assert safe_claude_response == claude_response

print("PASS: Claude response preservation")
print("PASS: Claude token usage preservation")


print("\n========== MCP JSON-RPC PAYLOAD ==========")

mcp_request = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {
        "name": "get_supplier_details",
        "arguments": {
            "supplier_code": "SUP-001"
        }
    }
}

safe_mcp = redactor.redact_json(mcp_request)

print(json.dumps(safe_mcp, indent=4))

assert safe_mcp == mcp_request

print("PASS: MCP protocol payload preservation")


print("\n========== SPRING BOOT REST RESPONSE ==========")

spring_response = {
    "success": True,
    "data": {
        "supplierCode": "SUP-001",
        "legalName": "Global Industrial Supply",
        "status": "ACTIVE",
        "qualificationStatus": "QUALIFIED",
        "riskLevel": "LOW"
    },
    "correlationId": "alex-test-001"
}

original = deepcopy(spring_response)

safe_spring = redactor.redact_json(spring_response)

print(json.dumps(safe_spring, indent=4))

assert safe_spring == original
assert spring_response == original
assert safe_spring is not spring_response

print("PASS: Spring Boot business response preservation")
print("PASS: Original payload remains unchanged")


print("\n========== URL REDACTION ==========")

url = (
    "https://example.com/api/suppliers"
    "?status=ACTIVE&api_key=simulated-key"
    "&access_token=simulated-token"
)

safe_url = redactor.redact_url(url)

print(safe_url)

assert "simulated-key" not in safe_url
assert "simulated-token" not in safe_url
assert "status=ACTIVE" in safe_url

print("PASS: URL query parameter redaction")


print("\n========== FREE TEXT REDACTION ==========")

text = (
    "Authentication failed: "
    "Bearer simulated-access-token "
    "client_secret=simulated-secret"
)

safe_text = redactor.redact_text(text)

print(safe_text)

assert "simulated-access-token" not in safe_text
assert "simulated-secret" not in safe_text

print("PASS: Free text credential redaction")


print("\n========== MALFORMED PAYLOAD ==========")

malformed = redactor.redact_payload(
    '{"password": "simulated-password"',
    "application/json",
)

print(json.dumps(malformed, indent=4))

assert malformed["_payload_omitted"] is True
assert "simulated-password" not in json.dumps(malformed)

print("PASS: Malformed payload safely omitted")


print("\n========== OVERSIZED PAYLOAD ==========")

oversized = b"x" * (redactor.max_payload_bytes + 1)

safe_oversized = redactor.redact_payload(oversized)

print(json.dumps(safe_oversized, indent=4))

assert safe_oversized["_payload_omitted"] is True

print("PASS: Oversized payload safely omitted")


print("\n========== STREAMING PAYLOAD ==========")

stream = redactor.redact_payload(
    'data: {"type": "message_start"}\n\n',
    "text/event-stream",
)

assert stream["_payload_omitted"] is True

print("PASS: Streaming payload safely deferred")


print("\nALL 16 PAYLOAD REDACTION VALIDATIONS PASSED\n")
PY

python - <<'PY'
import json
from decimal import Decimal

from rollingstone_http.audit_models import (
    HttpExchangeAudit,
    HttpExchangeType,
    HttpExchangeStatus,
    HttpRequestAudit,
    HttpResponseAudit,
    HttpPayloadAudit,
    HttpErrorAudit,
    PayloadCaptureStatus,
    LlmInvocationAudit,
    LlmTokenUsage,
    LlmPricingSnapshot,
    LlmCostBreakdown,
    CostCalculationStatus,
    McpInvocationAudit,
)

print("\n========== REST API AUDIT ==========")

rest_exchange = HttpExchangeAudit(
    source_application="supplier-mcp",
    target_application="supplier-reference-service",
    exchange_type=HttpExchangeType.REST_API,
    actor_name="Alex",
    actor_type="AI_EMPLOYEE",
    actor_subject="73078de0-aef9-447f-9271-042cfba47592",
    correlation_id="alex-audit-test-001",
    request=HttpRequestAudit(
        method="GET",
        url="http://localhost:8081/api/v1/suppliers",
        headers={
            "Authorization": "[REDACTED]",
            "X-Correlation-ID": "alex-audit-test-001",
        },
    ),
)

rest_exchange.complete(
    HttpResponseAudit(
        status_code=200,
        body=HttpPayloadAudit(
            capture_status=PayloadCaptureStatus.CAPTURED,
            content_type="application/json",
            payload={
                "success": True,
                "data": {"totalElements": 12},
            },
        ),
    ),
    duration_ms=74.5,
)

assert rest_exchange.status == HttpExchangeStatus.SUCCESS
assert rest_exchange.http_status_code == 200
assert rest_exchange.duration_ms == 74.5
assert rest_exchange.estimated_cost_usd is None

print(json.dumps(rest_exchange.to_summary_dict(), indent=4))

print("PASS: REST API audit creation")
print("PASS: Successful HTTP exchange lifecycle")
print("PASS: Non-LLM cost correctly unavailable")


print("\n========== CLAUDE TOKEN USAGE ==========")

usage = LlmTokenUsage(
    input_tokens=2450,
    output_tokens=320,
    cache_creation_input_tokens=500,
    cache_read_input_tokens=1000,
    cache_creation_5m_tokens=500,
    cache_creation_1h_tokens=0,
    usage_complete=True,
)

assert usage.total_input_tokens == 3950
assert usage.total_tokens == 4270

print("Uncached input tokens :", usage.input_tokens)
print("Cache creation tokens :", usage.cache_creation_input_tokens)
print("Cache read tokens     :", usage.cache_read_input_tokens)
print("Total input tokens    :", usage.total_input_tokens)
print("Output tokens         :", usage.output_tokens)
print("Total tokens          :", usage.total_tokens)

print("PASS: Claude input token aggregation")
print("PASS: Claude total token aggregation")


print("\n========== CLAUDE PRICING SNAPSHOT ==========")

pricing = LlmPricingSnapshot(
    model_id="demo-claude-model",
    input_price_per_million=Decimal("3.00"),
    output_price_per_million=Decimal("15.00"),
    cache_write_5m_price_per_million=Decimal("3.75"),
    cache_write_1h_price_per_million=Decimal("6.00"),
    cache_read_price_per_million=Decimal("0.30"),
    pricing_source="Synthetic test pricing",
)

million = Decimal("1000000")

input_cost = Decimal(2450) * Decimal("3.00") / million
output_cost = Decimal(320) * Decimal("15.00") / million
cache_write_cost = Decimal(500) * Decimal("3.75") / million
cache_read_cost = Decimal(1000) * Decimal("0.30") / million

total_cost = (
    input_cost
    + output_cost
    + cache_write_cost
    + cache_read_cost
)

assert total_cost == Decimal("0.014325")

cost = LlmCostBreakdown(
    calculation_status=CostCalculationStatus.CALCULATED,
    input_cost=input_cost,
    output_cost=output_cost,
    cache_write_5m_cost=cache_write_cost,
    cache_write_1h_cost=Decimal("0"),
    cache_read_cost=cache_read_cost,
    server_tool_cost=Decimal("0"),
    estimated_total_cost=total_cost,
    pricing_snapshot=pricing,
)

print("Input cost       : $", input_cost)
print("Output cost      : $", output_cost)
print("Cache write cost : $", cache_write_cost)
print("Cache read cost  : $", cache_read_cost)
print("Total cost       : $", total_cost)

print("PASS: Decimal monetary precision")
print("PASS: Pricing snapshot preservation")


print("\n========== CLAUDE HTTP EXCHANGE ==========")

llm_exchange = HttpExchangeAudit(
    source_application="ai-procurement-employee",
    target_application="anthropic-claude",
    exchange_type=HttpExchangeType.LLM,
    actor_name="Alex",
    correlation_id="alex-audit-test-001",
    request=HttpRequestAudit(
        method="POST",
        url="https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": "[REDACTED]",
            "Content-Type": "application/json",
        },
        body=HttpPayloadAudit(
            content_type="application/json",
            capture_status=PayloadCaptureStatus.CAPTURED,
            payload={
                "model": "demo-claude-model",
                "messages": [
                    {
                        "role": "user",
                        "content": "Find qualified suppliers.",
                    }
                ],
            },
        ),
    ),
    llm=LlmInvocationAudit(
        requested_model="demo-claude-model",
        response_model="demo-claude-model",
        provider_message_id="msg_test_001",
        stop_reason="tool_use",
        tool_use_count=1,
        tool_names=["search_suppliers"],
        token_usage=usage,
        cost=cost,
    ),
)

llm_exchange.complete(
    HttpResponseAudit(status_code=200),
    duration_ms=1420.5,
)

assert llm_exchange.total_input_tokens == 3950
assert llm_exchange.total_output_tokens == 320
assert llm_exchange.total_tokens == 4270
assert llm_exchange.estimated_cost_usd == Decimal("0.014325")

print(json.dumps(llm_exchange.to_summary_dict(), indent=4))

print("PASS: Claude exchange metrics")
print("PASS: Claude cost summary")


print("\n========== MCP PROTOCOL AUDIT ==========")

mcp_exchange = HttpExchangeAudit(
    source_application="ai-procurement-employee",
    target_application="supplier-mcp",
    exchange_type=HttpExchangeType.MCP,
    correlation_id="alex-audit-test-001",
    request=HttpRequestAudit(
        method="POST",
        url="http://localhost:9001/mcp",
    ),
    mcp=McpInvocationAudit(
        server_name="supplier-mcp",
        jsonrpc_request_id=1,
        method="tools/call",
        tool_name="search_suppliers",
        arguments={"risk_level": "LOW"},
        result={"supplier_count": 4},
        is_error=False,
    ),
)

mcp_exchange.complete(
    HttpResponseAudit(status_code=200),
    duration_ms=168.5,
)

assert mcp_exchange.mcp.tool_name == "search_suppliers"
assert mcp_exchange.mcp.arguments["risk_level"] == "LOW"
assert mcp_exchange.mcp.result["supplier_count"] == 4

print("PASS: MCP invocation metadata")


print("\n========== HTTP ERROR CLASSIFICATION ==========")

for code, expected in [
    (401, HttpExchangeStatus.CLIENT_ERROR),
    (403, HttpExchangeStatus.CLIENT_ERROR),
    (429, HttpExchangeStatus.CLIENT_ERROR),
    (500, HttpExchangeStatus.SERVER_ERROR),
    (503, HttpExchangeStatus.SERVER_ERROR),
]:
    exchange = HttpExchangeAudit(
        source_application="test-client",
        request=HttpRequestAudit(
            method="GET",
            url="http://localhost:8081/api/v1/suppliers",
        ),
    )

    exchange.complete(HttpResponseAudit(status_code=code))

    assert exchange.status == expected

    print(f"HTTP {code}: {exchange.status.value}")

print("PASS: HTTP error classification")


print("\n========== TIMEOUT AND RETRY AUDIT ==========")

failed_exchange = HttpExchangeAudit(
    source_application="supplier-mcp",
    target_application="supplier-reference-service",
    attempt_number=2,
    max_attempts=3,
    retry_group_id="retry-test-001",
    request=HttpRequestAudit(
        method="GET",
        url="http://localhost:8081/api/v1/suppliers",
    ),
)

failed_exchange.fail(
    HttpErrorAudit(
        error_type="ReadTimeout",
        error_message="Backend response timed out",
        retryable=True,
    ),
    status=HttpExchangeStatus.TIMEOUT,
    duration_ms=60000,
)

assert failed_exchange.status == HttpExchangeStatus.TIMEOUT
assert failed_exchange.attempt_number == 2
assert failed_exchange.error.retryable is True
assert failed_exchange.response is None

print("PASS: Timeout lifecycle")
print("PASS: Retry metadata preservation")


print("\n========== JSON SERIALIZATION ==========")

serialized = llm_exchange.to_audit_json()

restored = HttpExchangeAudit.model_validate_json(serialized)

assert restored.exchange_id == llm_exchange.exchange_id
assert restored.total_tokens == 4270
assert restored.estimated_cost_usd == Decimal("0.014325")
assert restored.request.body.payload == llm_exchange.request.body.payload

print("PASS: Complete JSON serialization")
print("PASS: JSON deserialization")
print("PASS: Decimal preservation during round trip")

print("\nALL 16 HTTP AUDIT MODEL VALIDATIONS PASSED\n")
PY

python - <<'PY'
import json
import logging
import tempfile
import stat

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from rollingstone_http.audit_models import (
    HttpExchangeAudit,
    HttpExchangeType,
    HttpRequestAudit,
    HttpResponseAudit,
    HttpPayloadAudit,
    PayloadCaptureStatus,
)

from rollingstone_governance.event_publisher import (
    AuditSink,
    AuditEventPublisher,
    AuditPublishingError,
    ConsoleAuditSink,
    JsonlAuditSink,
    InMemoryAuditSink,
    create_default_audit_publisher,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s",
)


def create_test_event(number=1):

    event = HttpExchangeAudit(
        execution_id="execution-test-001",
        correlation_id="correlation-test-001",
        actor_name="Alex",
        actor_type="AI_EMPLOYEE",
        source_application="supplier-mcp",
        target_application="supplier-reference-service",
        exchange_type=HttpExchangeType.REST_API,
        request=HttpRequestAudit(
            method="GET",
            url="http://localhost:8081/api/v1/suppliers",
            headers={
                "Authorization": "[REDACTED]",
                "X-Correlation-ID": "correlation-test-001",
            },
        ),
        attributes={
            "test_event_number": number,
        },
    )

    event.complete(
        HttpResponseAudit(
            status_code=200,
            body=HttpPayloadAudit(
                content_type="application/json",
                capture_status=PayloadCaptureStatus.CAPTURED,
                payload={
                    "success": True,
                    "data": {
                        "totalElements": 12,
                    },
                },
            ),
        ),
        duration_ms=75.5,
    )

    return event


with tempfile.TemporaryDirectory() as directory:

    audit_path = Path(directory) / "test-audit.jsonl"

    print("\n========== AUDIT SINK REGISTRATION ==========")

    publisher = AuditEventPublisher(
        enabled=True,
        fail_on_error=False,
    )

    memory_sink = InMemoryAuditSink(max_events=100)

    file_sink = JsonlAuditSink(
        audit_path,
        durable_write=True,
    )

    publisher.register_sink(memory_sink)
    publisher.register_sink(file_sink)
    publisher.register_sink(ConsoleAuditSink())

    assert len(publisher.sink_names) == 3

    print("Registered sinks:", publisher.sink_names)
    print("PASS: Multiple audit sink registration")


    print("\n========== AUDIT EVENT DISTRIBUTION ==========")

    event = create_test_event()

    result = publisher.publish(event)

    assert result.successful
    assert len(result.successful_destinations) == 3
    assert memory_sink.event_count == 1

    print(json.dumps(result.to_dict(), indent=4))

    print("PASS: Successful event distribution")
    print("PASS: In-memory audit storage")


    print("\n========== JSONL FILE PERSISTENCE ==========")

    assert audit_path.exists()

    persisted_events = file_sink.read_events()

    assert len(persisted_events) == 1

    restored = persisted_events[0]

    assert restored.exchange_id == event.exchange_id

    assert (
        restored.response.body.payload
        == event.response.body.payload
    )

    print(restored.to_audit_json())

    print("PASS: JSONL audit persistence")
    print("PASS: Complete response payload preservation")


    print("\n========== FILE ACCESS PROTECTION ==========")

    permissions = stat.S_IMODE(
        audit_path.stat().st_mode
    )

    print("Audit file permissions:", oct(permissions))

    assert permissions == 0o600

    print("PASS: Restricted audit file permissions")


    print("\n========== CORRELATION-BASED RETRIEVAL ==========")

    correlated = memory_sink.get_by_correlation_id(
        "correlation-test-001"
    )

    executions = memory_sink.get_by_execution_id(
        "execution-test-001"
    )

    retrieved = memory_sink.get_event(
        event.exchange_id
    )

    assert len(correlated) == 1
    assert len(executions) == 1
    assert retrieved is not None
    assert retrieved.exchange_id == event.exchange_id

    print("PASS: Correlation ID retrieval")
    print("PASS: Execution ID retrieval")
    print("PASS: Exchange ID retrieval")


    print("\n========== AUDIT RECORD ISOLATION ==========")

    retrieved.actor_name = "Modified Actor"

    original = memory_sink.get_event(
        event.exchange_id
    )

    assert original.actor_name == "Alex"

    print("PASS: Stored audit record isolation")


    print("\n========== CONCURRENT AUDIT PUBLISHING ==========")

    with ThreadPoolExecutor(max_workers=5) as executor:

        results = list(
            executor.map(
                publisher.publish,
                [create_test_event(i) for i in range(2, 12)],
            )
        )

    assert all(result.successful for result in results)

    assert memory_sink.event_count == 11
    assert len(file_sink.read_events()) == 11

    print("Memory audit records:", memory_sink.event_count)
    print("JSONL audit records :", len(file_sink.read_events()))

    print("PASS: Concurrent audit publishing")


    print("\n========== DESTINATION FAILURE ISOLATION ==========")

    class FailingAuditSink(AuditSink):

        @property
        def name(self):
            return "failing-test-sink"

        def publish(self, event):
            raise RuntimeError(
                "Simulated audit destination failure"
            )

    publisher.register_sink(FailingAuditSink())

    partial = publisher.publish(
        create_test_event(12)
    )

    assert partial.partially_successful

    assert "failing-test-sink" in partial.failed_destinations

    assert memory_sink.event_count == 12
    assert len(file_sink.read_events()) == 12

    print(json.dumps(partial.to_dict(), indent=4))

    print("PASS: Audit destination failure isolation")


    print("\n========== PUBLISHER STATISTICS ==========")

    statistics = publisher.get_statistics()

    print(json.dumps(statistics, indent=4))

    assert statistics["published_events"] == 11

    assert (
        statistics["partially_published_events"] == 1
    )

    assert statistics["failed_events"] == 0

    print("PASS: Audit delivery statistics")


    print("\n========== STRICT FAILURE POLICY ==========")

    strict_publisher = AuditEventPublisher(
        fail_on_error=True
    )

    strict_publisher.register_sink(
        FailingAuditSink()
    )

    try:

        strict_publisher.publish(create_test_event(13))

        raise AssertionError(
            "Expected AuditPublishingError"
        )

    except AuditPublishingError:

        print("PASS: Strict audit failure enforcement")

    strict_publisher.close()


    print("\n========== DISABLED AUDIT POLICY ==========")

    disabled = AuditEventPublisher(enabled=False)

    skipped = disabled.publish(create_test_event(14))

    assert skipped.skipped

    assert (
        disabled.get_statistics()["skipped_events"] == 1
    )

    print("PASS: Disabled audit policy")


    print("\n========== BOUNDED MEMORY STORAGE ==========")

    bounded = InMemoryAuditSink(max_events=2)

    for i in range(3):

        bounded.publish(create_test_event(i))

    assert bounded.event_count == 2
    assert bounded.evicted_events == 1

    print("PASS: Bounded memory storage")


    print("\n========== DEFAULT PUBLISHER FACTORY ==========")

    default_publisher = create_default_audit_publisher(
        audit_directory=directory,
        application_name="supplier-mcp",
        console_enabled=False,
        file_enabled=True,
        memory_enabled=True,
        durable_write=True,
    )

    default_result = default_publisher.publish(
        create_test_event(15)
    )

    assert default_result.successful

    assert (
        Path(directory)
        / "supplier-mcp-http-audit.jsonl"
    ).exists()

    print("PASS: Default publisher factory")

    default_publisher.close()
    publisher.close()

    assert publisher.sink_names == ()

    print("PASS: Publisher resource cleanup")


print("\nALL 18 AUDIT EVENT PUBLISHER VALIDATIONS PASSED\n")
PY

python - <<'PY'
import json

from rollingstone_common.execution_context import (
    ActorType,
    create_execution_context,
    execution_scope,
)

from rollingstone_http.audit_engine import HttpAuditEngine

from rollingstone_http.audit_models import (
    HttpExchangeType,
    HttpExchangeStatus,
    PayloadCaptureStatus,
    CostCalculationStatus,
)

from rollingstone_governance.event_publisher import (
    AuditEventPublisher,
    InMemoryAuditSink,
)

publisher = AuditEventPublisher(
    enabled=True,
    fail_on_error=True,
)

memory = InMemoryAuditSink(max_events=100)

publisher.register_sink(memory)

engine = HttpAuditEngine(publisher)

context = create_execution_context(
    actor_subject="73078de0-aef9-447f-9271-042cfba47592",
    actor_name="Alex",
    actor_type=ActorType.AI_EMPLOYEE,
    application_name="ai-procurement-employee",
    correlation_id="alex-engine-test-001",
)

json_headers = {
    "Content-Type": "application/json"
}


with execution_scope(context):

    print("\n========== ENDPOINT CLASSIFICATION ==========")

    endpoints = [
        (
            "http://localhost:8080/realms/rollingstone-procurement/protocol/openid-connect/token",
            HttpExchangeType.OAUTH2,
        ),
        (
            "http://localhost:8080/realms/rollingstone-procurement/protocol/openid-connect/certs",
            HttpExchangeType.OIDC,
        ),
        (
            "http://localhost:9001/mcp",
            HttpExchangeType.MCP,
        ),
        (
            "http://localhost:8081/api/v1/suppliers",
            HttpExchangeType.REST_API,
        ),
        (
            "https://api.anthropic.com/v1/messages",
            HttpExchangeType.LLM,
        ),
        (
            "http://localhost:8085/api/v1/audit",
            HttpExchangeType.GOVERNANCE,
        ),
    ]

    for url, expected in endpoints:

        actual, target = engine.classify_exchange(url)

        assert actual == expected

        print(f"PASS: {actual.value} -> {target}")


    print("\n========== KEYCLOAK TOKEN EXCHANGE ==========")

    oauth_handle = engine.begin_exchange(
        method="POST",
        url=endpoints[0][0],
        headers={
            "Content-Type": "application/x-www-form-urlencoded"
        },
        payload=(
            "grant_type=urn:ietf:params:oauth:grant-type:token-exchange"
            "&client_id=supplier-mcp"
            "&client_secret=simulated-secret"
            "&subject_token=simulated-jwt"
            "&audience=supplier-api"
        ),
    )

    engine.mark_response_headers(oauth_handle)

    oauth_event = engine.complete_exchange(
        oauth_handle,
        status_code=200,
        headers=json_headers,
        payload=json.dumps({
            "access_token": "simulated-api-token",
            "expires_in": 300,
            "token_type": "Bearer",
        }),
    )

    fields = {
        item["name"]: item["value"]
        for item in oauth_event.request.body.payload["form_fields"]
    }

    assert fields["client_secret"] == "[REDACTED]"
    assert fields["subject_token"] == "[REDACTED]"

    assert (
        oauth_event.response.body.payload["access_token"]
        == "[REDACTED]"
    )

    print(oauth_event.to_audit_json())

    print("PASS: OAuth2 request credential redaction")
    print("PASS: OAuth2 response token redaction")


    print("\n========== SPRING BOOT REST API ==========")

    rest_handle = engine.begin_exchange(
        method="GET",
        url="http://localhost:8081/api/v1/suppliers",
        headers={
            "Authorization": "Bearer simulated-api-token",
            "X-Correlation-ID": context.correlation_id,
        },
    )

    engine.mark_response_headers(rest_handle)

    rest_event = engine.complete_exchange(
        rest_handle,
        status_code=200,
        headers=json_headers,
        payload=json.dumps({
            "success": True,
            "data": {
                "totalElements": 12,
                "items": [
                    {
                        "supplierCode": "SUP-001",
                        "legalName": "Global Industrial Supply",
                        "riskLevel": "LOW",
                    }
                ],
            },
        }),
    )

    assert rest_event.status == HttpExchangeStatus.SUCCESS

    assert (
        rest_event.request.headers["Authorization"]
        == "[REDACTED]"
    )

    assert (
        rest_event.response.body.payload["data"]["totalElements"]
        == 12
    )

    assert rest_event.actor_subject == context.actor_subject
    assert rest_event.execution_id == context.execution_id
    assert rest_event.correlation_id == context.correlation_id

    assert rest_event.duration_ms >= 0
    assert rest_event.time_to_first_byte_ms >= 0

    print(json.dumps(rest_event.to_summary_dict(), indent=4))

    print("PASS: REST API payload capture")
    print("PASS: Execution context association")
    print("PASS: Original actor identity association")
    print("PASS: HTTP latency measurement")


    print("\n========== CLAUDE API AUDIT ==========")

    claude_handle = engine.begin_exchange(
        method="POST",
        url="https://api.anthropic.com/v1/messages",
        headers={
            "Content-Type": "application/json",
            "x-api-key": "YOUR_ANTHROPIC_API_KEY",
        },
        payload=json.dumps({
            "model": "demo-claude-model",
            "max_tokens": 4096,
            "messages": [
                {
                    "role": "user",
                    "content": "Find qualified suppliers.",
                }
            ],
        }),
    )

    claude_event = engine.complete_exchange(
        claude_handle,
        status_code=200,
        headers={
            "Content-Type": "application/json",
            "request-id": "req_demo_001",
        },
        payload=json.dumps({
            "id": "msg_demo_001",
            "model": "demo-claude-model",
            "stop_reason": "tool_use",
            "content": [
                {
                    "type": "tool_use",
                    "id": "toolu_demo_001",
                    "name": "search_suppliers",
                    "input": {
                        "risk_level": "LOW",
                    },
                }
            ],
            "usage": {
                "input_tokens": 2450,
                "output_tokens": 320,
                "cache_creation_input_tokens": 500,
                "cache_read_input_tokens": 1000,
                "cache_creation": {
                    "ephemeral_5m_input_tokens": 500,
                    "ephemeral_1h_input_tokens": 0,
                },
            },
        }),
    )

    assert (
        claude_event.request.headers["x-api-key"]
        == "[REDACTED]"
    )

    assert claude_event.llm.requested_model == "demo-claude-model"
    assert claude_event.llm.provider_message_id == "msg_demo_001"
    assert claude_event.llm.provider_request_id == "req_demo_001"

    assert claude_event.total_input_tokens == 3950
    assert claude_event.total_output_tokens == 320
    assert claude_event.total_tokens == 4270

    assert claude_event.llm.tool_use_count == 1
    assert claude_event.llm.tool_names == ["search_suppliers"]

    assert (
        claude_event.llm.cost.calculation_status
        == CostCalculationStatus.PENDING
    )

    print(json.dumps(claude_event.to_summary_dict(), indent=4))

    print("PASS: Claude API key redaction")
    print("PASS: Claude model and provider identifiers")
    print("PASS: Claude token usage extraction")
    print("PASS: Claude tool-use extraction")
    print("PASS: Claude cost calculation pending status")


    print("\n========== MCP JSON-RPC AUDIT ==========")

    mcp_handle = engine.begin_exchange(
        method="POST",
        url="http://localhost:9001/mcp",
        headers=json_headers,
        payload=json.dumps({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "search_suppliers",
                "arguments": {
                    "risk_level": "LOW",
                },
            },
        }),
    )

    mcp_event = engine.complete_exchange(
        mcp_handle,
        status_code=200,
        headers=json_headers,
        payload=json.dumps({
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "content": [
                    {
                        "type": "text",
                        "text": "4 suppliers found",
                    }
                ],
                "isError": False,
            },
        }),
    )

    assert mcp_event.mcp.method == "tools/call"
    assert mcp_event.mcp.jsonrpc_request_id == 1
    assert mcp_event.mcp.tool_name == "search_suppliers"
    assert mcp_event.mcp.arguments["risk_level"] == "LOW"
    assert mcp_event.mcp.is_error is False

    print("PASS: MCP JSON-RPC metadata extraction")
    print("PASS: MCP tool argument and result capture")


    print("\n========== MCP PROTOCOL ERROR ==========")

    error_handle = engine.begin_exchange(
        method="POST",
        url="http://localhost:9001/mcp",
        headers=json_headers,
        payload=json.dumps({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "unknown_tool",
                "arguments": {},
            },
        }),
    )

    error_event = engine.complete_exchange(
        error_handle,
        status_code=200,
        headers=json_headers,
        payload=json.dumps({
            "jsonrpc": "2.0",
            "id": 2,
            "error": {
                "code": -32602,
                "message": "Invalid tool name",
            },
        }),
    )

    assert error_event.http_status_code == 200
    assert error_event.mcp.is_error is True
    assert error_event.mcp.error_code == -32602

    print("PASS: MCP protocol error despite HTTP 200")


    print("\n========== HTTP FAILURE AUDIT ==========")

    failure_handle = engine.begin_exchange(
        method="GET",
        url="http://localhost:8081/api/v1/suppliers",
        attempt_number=2,
        max_attempts=3,
        retry_group_id="retry-test-001",
    )

    failure_event = engine.fail_exchange(
        failure_handle,
        TimeoutError("Simulated backend timeout"),
    )

    assert failure_event.status == HttpExchangeStatus.TIMEOUT
    assert failure_event.error.retryable is True
    assert failure_event.attempt_number == 2

    print("PASS: HTTP timeout classification")
    print("PASS: Retry metadata preservation")


    print("\n========== IDEMPOTENT FINALIZATION ==========")

    before = memory.event_count

    engine.complete_exchange(
        rest_handle,
        status_code=200,
    )

    assert memory.event_count == before

    print("PASS: Duplicate finalization prevention")


    print("\n========== STREAMING CAPTURE POLICY ==========")

    stream_body = engine.capture_payload(
        b'data: {"type": "message_start"}\n\n',
        content_type="text/event-stream",
    )

    assert (
        stream_body.capture_status
        == PayloadCaptureStatus.STREAMING
    )

    assert stream_body.streaming is True
    assert stream_body.payload_omitted is True

    print("PASS: Streaming payload safely deferred")


print("\n========== CORRELATED AUDIT JOURNAL ==========")

events = memory.get_by_correlation_id(
    "alex-engine-test-001"
)

assert len(events) == 6

for event in events:

    print(json.dumps(event.to_summary_dict(), indent=2))

print("PASS: All six HTTP exchanges correlated")


print("\n========== PUBLISHER STATISTICS ==========")

statistics = publisher.get_statistics()

print(json.dumps(statistics, indent=4))

assert statistics["published_events"] == 6
assert statistics["failed_events"] == 0

print("PASS: Successful audit event delivery")

publisher.close()

print("\nALL 26 HTTP AUDIT ENGINE VALIDATIONS PASSED\n")
PY

python - <<'PY'
import inspect
import importlib
import importlib.metadata

for package in ("httpx", "httpx2"):

    module = importlib.import_module(package)

    print(f"\n{'=' * 60}")
    print(f"PACKAGE: {package}")
    print("VERSION:", importlib.metadata.version(package))
    print("MODULE:", module.__file__)
    print("=" * 60)

    for class_name, methods in {
        "BaseTransport": [
            "handle_request",
            "close",
        ],
        "AsyncBaseTransport": [
            "handle_async_request",
            "aclose",
        ],
        "HTTPTransport": [
            "__init__",
            "handle_request",
        ],
        "AsyncHTTPTransport": [
            "__init__",
            "handle_async_request",
        ],
        "SyncByteStream": [
            "__iter__",
            "close",
        ],
        "AsyncByteStream": [
            "__aiter__",
            "aclose",
        ],
        "Client": [
            "__init__",
            "send",
        ],
        "AsyncClient": [
            "__init__",
            "send",
        ],
        "Request": [
            "__init__",
            "read",
            "aread",
        ],
        "Response": [
            "__init__",
            "read",
            "aread",
        ],
    }.items():

        cls = getattr(module, class_name, None)

        print(f"\n--- {class_name} ---")

        if cls is None:
            print("NOT AVAILABLE")
            continue

        for method_name in methods:

            method = getattr(cls, method_name, None)

            if method is None:
                print(f"{method_name}: NOT AVAILABLE")
                continue

            try:
                print(
                    f"{method_name}: "
                    f"{inspect.signature(method)}"
                )
            except (ValueError, TypeError):
                print(f"{method_name}: signature unavailable")


print("\n========== ANTHROPIC SDK ==========")

import anthropic

print(
    "Version:",
    importlib.metadata.version("anthropic"),
)

print(
    "Anthropic:",
    inspect.signature(anthropic.Anthropic),
)

print(
    "AsyncAnthropic:",
    inspect.signature(anthropic.AsyncAnthropic),
)


print("\n========== MCP SDK ==========")

from mcp.client.streamable_http import streamablehttp_client

print("Version:", importlib.metadata.version("mcp"))

print(
    "Streamable HTTP client:",
    inspect.signature(streamablehttp_client),
)

print("\nTRANSPORT INTERFACE INSPECTION COMPLETE")
PY

python - <<'PY'
import asyncio
import json

import httpx
import httpx2

from rollingstone_common.execution_context import (
    ActorType,
    create_execution_context,
    execution_scope,
)

from rollingstone_http.audit_engine import HttpAuditEngine

from rollingstone_http.audited_transport import (
    AuditedHttpClientFactory,
)

from rollingstone_http.audit_models import (
    HttpExchangeType,
    HttpExchangeStatus,
)

from rollingstone_governance.event_publisher import (
    AuditEventPublisher,
    InMemoryAuditSink,
)


publisher = AuditEventPublisher(
    enabled=True,
    fail_on_error=True,
)

memory = InMemoryAuditSink(max_events=100)

publisher.register_sink(memory)

engine = HttpAuditEngine(publisher)

factory = AuditedHttpClientFactory(engine)

context = create_execution_context(
    actor_name="Alex",
    actor_type=ActorType.AI_EMPLOYEE,
    application_name="ai-procurement-employee",
    correlation_id="alex-transport-test-001",
)


def supplier_response(library, request):

    assert request.headers["authorization"] == (
        "Bearer simulated-access-token"
    )

    return library.Response(
        status_code=200,
        json={
            "success": True,
            "data": {
                "supplierCode": "SUP-001",
                "legalName": "Global Industrial Supply",
                "riskLevel": "LOW",
            },
        },
    )


def claude_response(library, request):

    assert request.headers["x-api-key"] == (
        "YOUR_ANTHROPIC_API_KEY"
    )

    return library.Response(
        status_code=200,
        headers={
            "request-id": "req_demo_001",
        },
        json={
            "id": "msg_demo_001",
            "model": "demo-claude-model",
            "stop_reason": "end_turn",
            "content": [
                {
                    "type": "text",
                    "text": "Four qualified suppliers found.",
                }
            ],
            "usage": {
                "input_tokens": 2450,
                "output_tokens": 320,
                "cache_creation_input_tokens": 500,
                "cache_read_input_tokens": 1000,
            },
        },
    )


supplier_url = (
    "http://localhost:8081/api/v1/suppliers"
)

supplier_headers = {
    "Authorization": "Bearer simulated-access-token"
}

claude_url = "https://api.anthropic.com/v1/messages"

claude_headers = {
    "x-api-key": "YOUR_ANTHROPIC_API_KEY"
}

claude_request = {
    "model": "demo-claude-model",
    "max_tokens": 4096,
    "messages": [
        {
            "role": "user",
            "content": "Find qualified suppliers.",
        }
    ],
}


with execution_scope(context):

    print("\n========== HTTPX SYNCHRONOUS ==========")

    with factory.create_httpx_client(
        transport=httpx.MockTransport(
            lambda request: supplier_response(
                httpx, request
            )
        )
    ) as client:

        response = client.get(
            supplier_url,
            headers=supplier_headers,
        )

        assert response.status_code == 200

        assert (
            response.json()["data"]["supplierCode"]
            == "SUP-001"
        )

    event = memory.get_events()[-1]

    assert event.exchange_type == HttpExchangeType.REST_API

    assert (
        event.request.headers["authorization"]
        == "[REDACTED]"
    )

    assert (
        event.response.body.payload["data"]["supplierCode"]
        == "SUP-001"
    )

    print("PASS: HTTPX synchronous interception")
    print("PASS: Original authorization preserved in transport")
    print("PASS: Authorization redacted in audit")
    print("PASS: Business response preserved")


    print("\n========== HTTPX2 SYNCHRONOUS ==========")

    with factory.create_httpx2_client(
        transport=httpx2.MockTransport(
            lambda request: claude_response(
                httpx2, request
            )
        )
    ) as client:

        response = client.post(
            claude_url,
            headers=claude_headers,
            json=claude_request,
        )

        assert response.status_code == 200

    event = memory.get_events()[-1]

    assert event.exchange_type == HttpExchangeType.LLM

    assert event.request.headers["x-api-key"] == "[REDACTED]"

    assert event.total_input_tokens == 3950
    assert event.total_output_tokens == 320
    assert event.total_tokens == 4270

    print("PASS: HTTPX2 synchronous interception")
    print("PASS: Claude API key redaction")
    print("PASS: Claude token extraction")


    print("\n========== ASYNCHRONOUS TRANSPORTS ==========")

    async def validate_async():

        async with factory.create_async_httpx_client(
            transport=httpx.MockTransport(
                lambda request: supplier_response(
                    httpx, request
                )
            )
        ) as client:

            response = await client.get(
                supplier_url,
                headers=supplier_headers,
            )

            assert response.status_code == 200

        event = memory.get_events()[-1]

        assert event.exchange_type == HttpExchangeType.REST_API
        assert event.response.body.payload["success"] is True

        print("PASS: HTTPX asynchronous interception")

        async with factory.create_async_httpx2_client(
            transport=httpx2.MockTransport(
                lambda request: claude_response(
                    httpx2, request
                )
            )
        ) as client:

            response = await client.post(
                claude_url,
                headers=claude_headers,
                json=claude_request,
            )

            assert response.status_code == 200

        event = memory.get_events()[-1]

        assert event.exchange_type == HttpExchangeType.LLM
        assert event.total_tokens == 4270

        print("PASS: HTTPX2 asynchronous interception")

    asyncio.run(validate_async())


    print("\n========== STREAMING RESPONSE ==========")

    class TestStream(httpx.SyncByteStream):

        def __iter__(self):

            yield b'{"success":true,'
            yield b'"data":{"supplierCount":12}}'

        def close(self):

            pass

    def streaming_handler(request):

        return httpx.Response(
            200,
            headers={
                "Content-Type": "application/json"
            },
            stream=TestStream(),
        )

    before = memory.event_count

    with factory.create_httpx_client(
        transport=httpx.MockTransport(
            streaming_handler
        )
    ) as client:

        with client.stream(
            "GET",
            supplier_url,
        ) as response:

            assert memory.event_count == before

            print("PASS: Response not prematurely consumed")

            received = b"".join(response.iter_raw())

            assert (
                json.loads(received)["data"]["supplierCount"]
                == 12
            )

    event = memory.get_events()[-1]

    assert memory.event_count == before + 1

    assert event.attributes["response_stream_complete"]

    assert (
        event.response.body.payload["data"]["supplierCount"]
        == 12
    )

    assert (
        event.attributes["response_wire_bytes"]
        == len(received)
    )

    print("PASS: Streaming response body observation")
    print("PASS: Streaming response byte accounting")


    print("\n========== SSE STREAM PRESERVATION ==========")

    class TestSseStream(httpx.SyncByteStream):

        def __iter__(self):

            yield b'event: message\n'
            yield b'data: {"jsonrpc":"2.0","id":1}\n\n'

        def close(self):

            pass

    def sse_handler(request):

        return httpx.Response(
            200,
            headers={
                "Content-Type": "text/event-stream"
            },
            stream=TestSseStream(),
        )

    with factory.create_httpx_client(
        transport=httpx.MockTransport(
            sse_handler
        )
    ) as client:

        with client.stream(
            "GET",
            "http://localhost:9001/mcp",
        ) as response:

            data = b"".join(response.iter_raw())

            assert b"event: message" in data
            assert b'"jsonrpc":"2.0"' in data

    event = memory.get_events()[-1]

    assert event.exchange_type == HttpExchangeType.MCP
    assert event.attributes["response_is_event_stream"]
    assert event.response.body.streaming

    print("PASS: SSE stream preserved")
    print("PASS: SSE audit classification")


    print("\n========== HTTP ERROR RESPONSE ==========")

    with factory.create_httpx_client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                401,
                json={
                    "error": "Unauthorized"
                },
            )
        )
    ) as client:

        response = client.get(supplier_url)

        assert response.status_code == 401

    event = memory.get_events()[-1]

    assert event.status == HttpExchangeStatus.CLIENT_ERROR
    assert event.http_status_code == 401

    print("PASS: HTTP 401 audit classification")


    print("\n========== TRANSPORT TIMEOUT ==========")

    def timeout_handler(request):

        raise httpx.ReadTimeout(
            "Simulated backend timeout",
            request=request,
        )

    with factory.create_httpx_client(
        transport=httpx.MockTransport(
            timeout_handler
        )
    ) as client:

        try:

            client.get(supplier_url)

            raise AssertionError(
                "Expected ReadTimeout"
            )

        except httpx.ReadTimeout:

            print("PASS: Original timeout propagated")

    event = memory.get_events()[-1]

    assert event.status == HttpExchangeStatus.TIMEOUT
    assert event.error.retryable is True

    print("PASS: Transport timeout audited")


    print("\n========== EARLY STREAM CLOSURE ==========")

    with factory.create_httpx_client(
        transport=httpx.MockTransport(
            streaming_handler
        )
    ) as client:

        with client.stream(
            "GET",
            supplier_url,
        ) as response:

            assert response.status_code == 200

    event = memory.get_events()[-1]

    assert event.attributes["response_closed_early"]

    assert (
        event.attributes["response_stream_complete"]
        is False
    )

    print("PASS: Incomplete response stream detected")


    print("\n========== MCP CLIENT FACTORY ==========")

    async def validate_mcp_factory():

        async with factory.create_mcp_http_client(
            headers={
                "Authorization": "Bearer simulated-mcp-token"
            },
            timeout=httpx.Timeout(30.0),
        ) as client:

            assert isinstance(
                client,
                httpx.AsyncClient,
            )

            assert client.headers["authorization"] == (
                "Bearer simulated-mcp-token"
            )

    asyncio.run(validate_mcp_factory())

    print("PASS: MCP-compatible HTTP client factory")


print("\n========== CORRELATED HTTP AUDIT JOURNAL ==========")

events = memory.get_by_correlation_id(
    "alex-transport-test-001"
)

assert len(events) == 9

for index, event in enumerate(events, start=1):

    print(
        f"{index:02d} | "
        f"{event.exchange_type.value:10s} | "
        f"{event.status.value:15s} | "
        f"HTTP={event.http_status_code} | "
        f"Tokens={event.total_tokens} | "
        f"Target={event.target_application}"
    )

print("PASS: All nine HTTP exchanges correlated")


print("\n========== CREDENTIAL LEAKAGE CHECK ==========")

journal = json.dumps([
    event.to_audit_dict()
    for event in events
])

for secret in (
    "simulated-access-token",
    "YOUR_ANTHROPIC_API_KEY",
):

    assert secret not in journal

print("PASS: No simulated credentials in audit journal")


print("\n========== PUBLISHER STATISTICS ==========")

statistics = publisher.get_statistics()

print(json.dumps(statistics, indent=4))

assert statistics["published_events"] == 9
assert statistics["failed_events"] == 0

print("PASS: All audit records successfully delivered")

publisher.close()

print("\nALL 23 AUDITED TRANSPORT VALIDATIONS PASSED\n")
PY

python - <<'PY'
from rollingstone_common.configuration import get_settings

settings = get_settings()

print("\n========== HTTP CONFIGURATION ==========\n")

for name in type(settings).model_fields:

    if name.startswith("http_"):

        print(f"{name:45s} = {getattr(settings, name)}")

print("\nCONFIGURATION INSPECTION COMPLETE\n")
PY

python - <<'PY'
from pathlib import Path
import re
import py_compile

path = Path("rollingstone_http/audited_transport.py")

source = path.read_text(encoding="utf-8")

replacements = {
    "http_connect_timeout": "http_connect_timeout_seconds",
    "http_read_timeout": "http_read_timeout_seconds",
    "http_write_timeout": "http_write_timeout_seconds",
    "http_pool_timeout": "http_pool_timeout_seconds",
}

print("\n========== CONFIGURATION REFERENCE CORRECTION ==========\n")

for old, new in replacements.items():

    source, count = re.subn(
        rf"\b{old}\b",
        new,
        source,
    )

    print(f"{old} -> {new}: {count} replacement(s)")

compile(source, str(path), "exec")

path.write_text(source, encoding="utf-8")

py_compile.compile(str(path), doraise=True)

print("\nPASS: Configuration references corrected")
print("PASS: Python syntax validation")

print("\nCORRECTION COMPLETE\n")
PY

python - <<'PY'
import asyncio
import json

import httpx
import httpx2

from rollingstone_common.execution_context import (
    ActorType,
    create_execution_context,
    execution_scope,
)

from rollingstone_http.audit_engine import HttpAuditEngine

from rollingstone_http.audited_transport import (
    AuditedHttpClientFactory,
)

from rollingstone_http.audit_models import (
    HttpExchangeType,
    HttpExchangeStatus,
)

from rollingstone_governance.event_publisher import (
    AuditEventPublisher,
    InMemoryAuditSink,
)


publisher = AuditEventPublisher(
    enabled=True,
    fail_on_error=True,
)

memory = InMemoryAuditSink(max_events=100)

publisher.register_sink(memory)

engine = HttpAuditEngine(publisher)

factory = AuditedHttpClientFactory(engine)

context = create_execution_context(
    actor_name="Alex",
    actor_type=ActorType.AI_EMPLOYEE,
    application_name="ai-procurement-employee",
    correlation_id="alex-transport-test-001",
)


def supplier_response(library, request):

    assert request.headers["authorization"] == (
        "Bearer simulated-access-token"
    )

    return library.Response(
        status_code=200,
        json={
            "success": True,
            "data": {
                "supplierCode": "SUP-001",
                "legalName": "Global Industrial Supply",
                "riskLevel": "LOW",
            },
        },
    )


def claude_response(library, request):

    assert request.headers["x-api-key"] == (
        "YOUR_ANTHROPIC_API_KEY"
    )

    return library.Response(
        status_code=200,
        headers={
            "request-id": "req_demo_001",
        },
        json={
            "id": "msg_demo_001",
            "model": "demo-claude-model",
            "stop_reason": "end_turn",
            "content": [
                {
                    "type": "text",
                    "text": "Four qualified suppliers found.",
                }
            ],
            "usage": {
                "input_tokens": 2450,
                "output_tokens": 320,
                "cache_creation_input_tokens": 500,
                "cache_read_input_tokens": 1000,
            },
        },
    )


supplier_url = (
    "http://localhost:8081/api/v1/suppliers"
)

supplier_headers = {
    "Authorization": "Bearer simulated-access-token"
}

claude_url = "https://api.anthropic.com/v1/messages"

claude_headers = {
    "x-api-key": "YOUR_ANTHROPIC_API_KEY"
}

claude_request = {
    "model": "demo-claude-model",
    "max_tokens": 4096,
    "messages": [
        {
            "role": "user",
            "content": "Find qualified suppliers.",
        }
    ],
}


with execution_scope(context):

    print("\n========== HTTPX SYNCHRONOUS ==========")

    with factory.create_httpx_client(
        transport=httpx.MockTransport(
            lambda request: supplier_response(
                httpx, request
            )
        )
    ) as client:

        response = client.get(
            supplier_url,
            headers=supplier_headers,
        )

        assert response.status_code == 200

        assert (
            response.json()["data"]["supplierCode"]
            == "SUP-001"
        )

    event = memory.get_events()[-1]

    assert event.exchange_type == HttpExchangeType.REST_API

    assert (
        event.request.headers["authorization"]
        == "[REDACTED]"
    )

    assert (
        event.response.body.payload["data"]["supplierCode"]
        == "SUP-001"
    )

    print("PASS: HTTPX synchronous interception")
    print("PASS: Original authorization preserved in transport")
    print("PASS: Authorization redacted in audit")
    print("PASS: Business response preserved")


    print("\n========== HTTPX2 SYNCHRONOUS ==========")

    with factory.create_httpx2_client(
        transport=httpx2.MockTransport(
            lambda request: claude_response(
                httpx2, request
            )
        )
    ) as client:

        response = client.post(
            claude_url,
            headers=claude_headers,
            json=claude_request,
        )

        assert response.status_code == 200

    event = memory.get_events()[-1]

    assert event.exchange_type == HttpExchangeType.LLM

    assert event.request.headers["x-api-key"] == "[REDACTED]"

    assert event.total_input_tokens == 3950
    assert event.total_output_tokens == 320
    assert event.total_tokens == 4270

    print("PASS: HTTPX2 synchronous interception")
    print("PASS: Claude API key redaction")
    print("PASS: Claude token extraction")


    print("\n========== ASYNCHRONOUS TRANSPORTS ==========")

    async def validate_async():

        async with factory.create_async_httpx_client(
            transport=httpx.MockTransport(
                lambda request: supplier_response(
                    httpx, request
                )
            )
        ) as client:

            response = await client.get(
                supplier_url,
                headers=supplier_headers,
            )

            assert response.status_code == 200

        event = memory.get_events()[-1]

        assert event.exchange_type == HttpExchangeType.REST_API
        assert event.response.body.payload["success"] is True

        print("PASS: HTTPX asynchronous interception")

        async with factory.create_async_httpx2_client(
            transport=httpx2.MockTransport(
                lambda request: claude_response(
                    httpx2, request
                )
            )
        ) as client:

            response = await client.post(
                claude_url,
                headers=claude_headers,
                json=claude_request,
            )

            assert response.status_code == 200

        event = memory.get_events()[-1]

        assert event.exchange_type == HttpExchangeType.LLM
        assert event.total_tokens == 4270

        print("PASS: HTTPX2 asynchronous interception")

    asyncio.run(validate_async())


    print("\n========== STREAMING RESPONSE ==========")

    class TestStream(httpx.SyncByteStream):

        def __iter__(self):

            yield b'{"success":true,'
            yield b'"data":{"supplierCount":12}}'

        def close(self):

            pass

    def streaming_handler(request):

        return httpx.Response(
            200,
            headers={
                "Content-Type": "application/json"
            },
            stream=TestStream(),
        )

    before = memory.event_count

    with factory.create_httpx_client(
        transport=httpx.MockTransport(
            streaming_handler
        )
    ) as client:

        with client.stream(
            "GET",
            supplier_url,
        ) as response:

            assert memory.event_count == before

            print("PASS: Response not prematurely consumed")

            received = b"".join(response.iter_raw())

            assert (
                json.loads(received)["data"]["supplierCount"]
                == 12
            )

    event = memory.get_events()[-1]

    assert memory.event_count == before + 1

    assert event.attributes["response_stream_complete"]

    assert (
        event.response.body.payload["data"]["supplierCount"]
        == 12
    )

    assert (
        event.attributes["response_wire_bytes"]
        == len(received)
    )

    print("PASS: Streaming response body observation")
    print("PASS: Streaming response byte accounting")


    print("\n========== SSE STREAM PRESERVATION ==========")

    class TestSseStream(httpx.SyncByteStream):

        def __iter__(self):

            yield b'event: message\n'
            yield b'data: {"jsonrpc":"2.0","id":1}\n\n'

        def close(self):

            pass

    def sse_handler(request):

        return httpx.Response(
            200,
            headers={
                "Content-Type": "text/event-stream"
            },
            stream=TestSseStream(),
        )

    with factory.create_httpx_client(
        transport=httpx.MockTransport(
            sse_handler
        )
    ) as client:

        with client.stream(
            "GET",
            "http://localhost:9001/mcp",
        ) as response:

            data = b"".join(response.iter_raw())

            assert b"event: message" in data
            assert b'"jsonrpc":"2.0"' in data

    event = memory.get_events()[-1]

    assert event.exchange_type == HttpExchangeType.MCP
    assert event.attributes["response_is_event_stream"]
    assert event.response.body.streaming

    print("PASS: SSE stream preserved")
    print("PASS: SSE audit classification")


    print("\n========== HTTP ERROR RESPONSE ==========")

    with factory.create_httpx_client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                401,
                json={
                    "error": "Unauthorized"
                },
            )
        )
    ) as client:

        response = client.get(supplier_url)

        assert response.status_code == 401

    event = memory.get_events()[-1]

    assert event.status == HttpExchangeStatus.CLIENT_ERROR
    assert event.http_status_code == 401

    print("PASS: HTTP 401 audit classification")


    print("\n========== TRANSPORT TIMEOUT ==========")

    def timeout_handler(request):

        raise httpx.ReadTimeout(
            "Simulated backend timeout",
            request=request,
        )

    with factory.create_httpx_client(
        transport=httpx.MockTransport(
            timeout_handler
        )
    ) as client:

        try:

            client.get(supplier_url)

            raise AssertionError(
                "Expected ReadTimeout"
            )

        except httpx.ReadTimeout:

            print("PASS: Original timeout propagated")

    event = memory.get_events()[-1]

    assert event.status == HttpExchangeStatus.TIMEOUT
    assert event.error.retryable is True

    print("PASS: Transport timeout audited")


    print("\n========== EARLY STREAM CLOSURE ==========")

    with factory.create_httpx_client(
        transport=httpx.MockTransport(
            streaming_handler
        )
    ) as client:

        with client.stream(
            "GET",
            supplier_url,
        ) as response:

            assert response.status_code == 200

    event = memory.get_events()[-1]

    assert event.attributes["response_closed_early"]

    assert (
        event.attributes["response_stream_complete"]
        is False
    )

    print("PASS: Incomplete response stream detected")


    print("\n========== MCP CLIENT FACTORY ==========")

    async def validate_mcp_factory():

        async with factory.create_mcp_http_client(
            headers={
                "Authorization": "Bearer simulated-mcp-token"
            },
            timeout=httpx.Timeout(30.0),
        ) as client:

            assert isinstance(
                client,
                httpx.AsyncClient,
            )

            assert client.headers["authorization"] == (
                "Bearer simulated-mcp-token"
            )

    asyncio.run(validate_mcp_factory())

    print("PASS: MCP-compatible HTTP client factory")


print("\n========== CORRELATED HTTP AUDIT JOURNAL ==========")

events = memory.get_by_correlation_id(
    "alex-transport-test-001"
)

assert len(events) == 9

for index, event in enumerate(events, start=1):

    print(
        f"{index:02d} | "
        f"{event.exchange_type.value:10s} | "
        f"{event.status.value:15s} | "
        f"HTTP={event.http_status_code} | "
        f"Tokens={event.total_tokens} | "
        f"Target={event.target_application}"
    )

print("PASS: All nine HTTP exchanges correlated")


print("\n========== CREDENTIAL LEAKAGE CHECK ==========")

journal = json.dumps([
    event.to_audit_dict()
    for event in events
])

for secret in (
    "simulated-access-token",
    "YOUR_ANTHROPIC_API_KEY",
):

    assert secret not in journal

print("PASS: No simulated credentials in audit journal")


print("\n========== PUBLISHER STATISTICS ==========")

statistics = publisher.get_statistics()

print(json.dumps(statistics, indent=4))

assert statistics["published_events"] == 9
assert statistics["failed_events"] == 0

print("PASS: All audit records successfully delivered")

publisher.close()

print("\nALL 23 AUDITED TRANSPORT VALIDATIONS PASSED\n")
PY

python - <<'PY'
import json
import logging

from rollingstone_common.execution_context import (
    ActorType,
    create_execution_context,
    execution_scope,
)

from rollingstone_http.audit_engine import HttpAuditEngine

from rollingstone_http.audited_transport import (
    AuditedHttpClientFactory,
)

from rollingstone_http.audit_models import (
    HttpExchangeType,
    HttpExchangeStatus,
)

from rollingstone_governance.event_publisher import (
    create_default_audit_publisher,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s",
)

publisher = create_default_audit_publisher(
    audit_directory="audit",
    application_name="keycloak-connectivity-test",
    console_enabled=True,
    file_enabled=True,
    memory_enabled=True,
    durable_write=True,
    fail_on_error=True,
)

memory = publisher.get_sink("memory")

engine = HttpAuditEngine(publisher)

factory = AuditedHttpClientFactory(engine)

context = create_execution_context(
    actor_name="Keycloak Connectivity Test",
    actor_type=ActorType.SYSTEM,
    application_name="keycloak-connectivity-test",
    correlation_id="live-keycloak-test-001",
)

discovery_url = (
    "http://localhost:8080"
    "/realms/rollingstone-procurement"
    "/.well-known/openid-configuration"
)

print("\n========== LIVE KEYCLOAK DISCOVERY REQUEST ==========\n")

with execution_scope(context):

    with factory.create_httpx_client(
        headers={
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "X-Correlation-ID": context.correlation_id,
        }
    ) as client:

        response = client.get(discovery_url)

        print("HTTP Status:", response.status_code)

        response.raise_for_status()

        discovery = response.json()

        print("\n========== KEYCLOAK OIDC METADATA ==========\n")

        for name in (
            "issuer",
            "authorization_endpoint",
            "token_endpoint",
            "jwks_uri",
            "userinfo_endpoint",
            "introspection_endpoint",
            "end_session_endpoint",
            "grant_types_supported",
        ):

            print(
                f"{name}: "
                f"{json.dumps(discovery.get(name), indent=2)}"
            )


print("\n========== LIVE HTTP AUDIT RECORD ==========\n")

events = memory.get_events()

assert len(events) == 1

event = events[0]

assert event.exchange_type == HttpExchangeType.OIDC
assert event.status == HttpExchangeStatus.SUCCESS
assert event.http_status_code == 200
assert event.response.body.payload is not None

assert (
    event.correlation_id
    == "live-keycloak-test-001"
)

assert (
    event.response.body.payload["issuer"]
    == discovery["issuer"]
)

print(event.to_audit_json())

print("\n========== LIVE HTTP METRICS ==========\n")

print("Exchange ID       :", event.exchange_id)
print("Execution ID      :", event.execution_id)
print("Correlation ID    :", event.correlation_id)
print("Target            :", event.target_application)
print("Exchange Type     :", event.exchange_type.value)
print("HTTP Status       :", event.http_status_code)
print("HTTP Version      :", event.response.http_version)
print("Duration (ms)     :", event.duration_ms)
print("Header latency    :", event.time_to_first_byte_ms)
print("Response bytes    :", event.attributes.get("response_wire_bytes"))
print("Payload status    :", event.response.body.capture_status.value)

print("\n========== AUDIT FILE VERIFICATION ==========\n")

file_sink = publisher.get_sink("jsonl")

persisted_events = file_sink.read_events()

assert any(
    record.exchange_id == event.exchange_id
    for record in persisted_events
)

print("Audit file:", file_sink.file_path.resolve())

print("\nPASS: Live Keycloak connectivity")
print("PASS: Actual HTTP transport interception")
print("PASS: OIDC discovery document capture")
print("PASS: Real HTTP latency measurement")
print("PASS: Execution context correlation")
print("PASS: Persistent JSONL audit storage")

publisher.close()

print("\nALL 6 LIVE KEYCLOAK VALIDATIONS PASSED\n")
PY

python - <<'PY'
import json
import logging
import getpass

import jwt

from rollingstone_common.execution_context import (
    ActorType,
    create_execution_context,
    execution_scope,
)

from rollingstone_http.audit_engine import HttpAuditEngine

from rollingstone_http.audited_transport import (
    AuditedHttpClientFactory,
)

from rollingstone_http.audit_models import (
    HttpExchangeType,
    HttpExchangeStatus,
)

from rollingstone_governance.event_publisher import (
    create_default_audit_publisher,
)

from rollingstone_security.oauth2_token_client import (
    OAuth2TokenClient,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s",
)

print("\n========== OAUTH2 CLIENT CONFIGURATION ==========\n")

client_id = "ai-procurement-employee"

client_secret = getpass.getpass(
    "Enter ai-procurement-employee client secret: "
)

assert client_secret.strip(), "Client secret is required"

publisher = create_default_audit_publisher(
    audit_directory="audit",
    application_name="oauth2-client-test",
    console_enabled=True,
    file_enabled=True,
    memory_enabled=True,
    durable_write=True,
    fail_on_error=True,
)

memory = publisher.get_sink("memory")

engine = HttpAuditEngine(publisher)

factory = AuditedHttpClientFactory(engine)

context = create_execution_context(
    actor_name="Alex",
    actor_type=ActorType.AI_EMPLOYEE,
    application_name="ai-procurement-employee",
    correlation_id="alex-oauth2-live-001",
)

with execution_scope(context):

    with OAuth2TokenClient(
        factory,
        client_id=client_id,
        client_secret=client_secret,
        refresh_buffer_seconds=30,
    ) as token_client:

        print("\n========== LIVE CLIENT CREDENTIALS GRANT ==========")

        token = token_client.get_client_credentials_token(
            scope="access-supplier-mcp",
        )

        assert token.get_access_token()
        assert token.token_type.lower() == "bearer"
        assert token.expires_in > 0

        print("Client ID       :", client_id)
        print("Requested scope : access-supplier-mcp")
        print("Token type      :", token.token_type)
        print("Expires in      :", token.expires_in, "seconds")
        print("Granted scope   :", token.scope)

        print("PASS: Live OAuth2 Client Credentials Grant")
        print("PASS: Valid token response structure")


        print("\n========== JWT CLAIMS INSPECTION ==========")

        claims = jwt.decode(
            token.get_access_token(),
            options={
                "verify_signature": False,
            },
        )

        audience = claims.get("aud", [])

        if isinstance(audience, str):

            audience = [audience]

        roles = claims.get(
            "realm_access", {}
        ).get("roles", [])

        safe_claims = {
            "iss": claims.get("iss"),
            "sub": claims.get("sub"),
            "aud": audience,
            "azp": claims.get("azp"),
            "preferred_username": claims.get(
                "preferred_username"
            ),
            "iat": claims.get("iat"),
            "exp": claims.get("exp"),
            "scope": claims.get("scope"),
            "realm_roles": roles,
        }

        print(json.dumps(safe_claims, indent=4))

        assert claims["iss"] == (
            "http://localhost:8080"
            "/realms/rollingstone-procurement"
        )

        assert "supplier-mcp" in audience

        assert claims["azp"] == client_id

        assert "supplier.read" in roles

        assert "procurement.approve" not in roles

        assert "supplier.update" not in roles

        print("PASS: Expected issuer claim")
        print("PASS: Supplier MCP audience claim")
        print("PASS: Authorized party claim")
        print("PASS: Supplier read permission claim")
        print("PASS: Restricted role claims")


        print("\n========== TOKEN CACHE VALIDATION ==========")

        cached_token = (
            token_client.get_client_credentials_token(
                scope="access-supplier-mcp",
            )
        )

        assert (
            cached_token.get_access_token()
            == token.get_access_token()
        )

        statistics = token_client.get_statistics()

        assert statistics["cache_hits"] == 1
        assert statistics["token_requests"] == 1

        print(json.dumps(statistics, indent=4))

        print("PASS: Client credentials token caching")
        print("PASS: No redundant Keycloak HTTP request")


        print("\n========== FORCED TOKEN REFRESH ==========")

        refreshed_token = (
            token_client.get_client_credentials_token(
                scope="access-supplier-mcp",
                force_refresh=True,
            )
        )

        assert refreshed_token.get_access_token()

        statistics = token_client.get_statistics()

        assert statistics["token_requests"] == 2

        print(json.dumps(statistics, indent=4))

        print("PASS: Forced token refresh")


        print("\n========== TOKEN CACHE INVALIDATION ==========")

        token_client.invalidate_cached_token(
            scope="access-supplier-mcp",
        )

        statistics = token_client.get_statistics()

        assert statistics["cached_tokens"] == 0

        print("PASS: Token cache invalidation")


    assert token_client.get_statistics()["closed"]

    print("PASS: OAuth2 HTTP client resource cleanup")


print("\n========== OAUTH2 HTTP AUDIT JOURNAL ==========")

events = memory.get_events()

assert len(events) == 2

for index, event in enumerate(events, start=1):

    assert event.exchange_type == HttpExchangeType.OAUTH2

    assert event.status == HttpExchangeStatus.SUCCESS

    assert event.http_status_code == 200

    assert event.correlation_id == "alex-oauth2-live-001"

    assert (
        event.request.headers["authorization"]
        == "[REDACTED]"
    )

    assert (
        event.response.body.payload["access_token"]
        == "[REDACTED]"
    )

    print(f"\nHTTP Exchange {index}")

    print(json.dumps(
        event.to_summary_dict(),
        indent=4,
    ))

print("PASS: Live OAuth2 HTTP exchange auditing")
print("PASS: HTTP Basic credential redaction")
print("PASS: Access token response redaction")
print("PASS: Execution correlation")


print("\n========== CREDENTIAL LEAKAGE VALIDATION ==========")

file_sink = publisher.get_sink("jsonl")

persisted_events = file_sink.read_events()

current_ids = {
    event.exchange_id
    for event in events
}

current_records = [
    event for event in persisted_events
    if event.exchange_id in current_ids
]

assert len(current_records) == 2

journal = json.dumps([
    event.to_audit_dict()
    for event in events + current_records
])

assert client_secret not in journal

assert token.get_access_token() not in journal

assert refreshed_token.get_access_token() not in journal

print("PASS: No client secret in audit journal")
print("PASS: No raw access tokens in audit journal")


print("\n========== PERSISTENT AUDIT VERIFICATION ==========")

print("Audit file:", file_sink.file_path.resolve())

print("PASS: Persistent OAuth2 audit storage")


print("\n========== AUDIT PUBLISHER STATISTICS ==========")

statistics = publisher.get_statistics()

print(json.dumps(statistics, indent=4))

assert statistics["published_events"] == 2
assert statistics["failed_events"] == 0

print("PASS: Successful audit event delivery")

publisher.close()

print("\nALL 20 LIVE OAUTH2 CLIENT VALIDATIONS PASSED\n")
PY

python - <<'PY'
import json
import logging
import getpass
import base64

import jwt

from rollingstone_common.execution_context import (
    ActorType,
    create_execution_context,
    execution_scope,
)

from rollingstone_http.audit_engine import HttpAuditEngine

from rollingstone_http.audited_transport import (
    AuditedHttpClientFactory,
)

from rollingstone_http.audit_models import (
    HttpExchangeType,
    HttpExchangeStatus,
)

from rollingstone_governance.event_publisher import (
    create_default_audit_publisher,
)

from rollingstone_security.oauth2_token_client import (
    OAuth2TokenClient,
)

from rollingstone_security.jwt_validator import (
    KeycloakJwtValidator,
    JwtValidationError,
    JwtAuthorizationError,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s",
)

client_id = "ai-procurement-employee"

client_secret = getpass.getpass(
    "Enter ai-procurement-employee client secret: "
)

assert client_secret.strip(), "Client secret is required"

publisher = create_default_audit_publisher(
    audit_directory="audit",
    application_name="jwt-validation-test",
    console_enabled=True,
    file_enabled=True,
    memory_enabled=True,
    durable_write=True,
    fail_on_error=True,
)

memory = publisher.get_sink("memory")

engine = HttpAuditEngine(publisher)

factory = AuditedHttpClientFactory(engine)

context = create_execution_context(
    actor_name="JWT Security Validation Test",
    actor_type=ActorType.SYSTEM,
    application_name="jwt-validation-test",
    correlation_id="alex-jwt-validation-001",
)


def expect_rejection(
    description,
    expected_exception,
    operation,
):

    try:

        operation()

    except expected_exception as error:

        print(f"PASS: {description}")
        print(f"      Rejection reason: {error}")

    else:

        raise AssertionError(
            f"Security validation failed: {description}"
        )


with execution_scope(context):

    print("\n========== LIVE ACCESS TOKEN ACQUISITION ==========")

    with OAuth2TokenClient(
        factory,
        client_id=client_id,
        client_secret=client_secret,
    ) as token_client:

        token = token_client.get_client_credentials_token(
            scope="access-supplier-mcp",
        )

    raw_token = token.get_access_token()

    authorization = f"Bearer {raw_token}"

    print("PASS: Live Keycloak access token acquisition")


    with KeycloakJwtValidator(
        factory,
        expected_audience="supplier-mcp",
        allowed_authorized_parties={
            "ai-procurement-employee",
        },
        ai_employee_clients={
            "ai-procurement-employee",
        },
    ) as validator:

        print("\n========== CRYPTOGRAPHIC JWT VALIDATION ==========")

        principal = validator.validate_token(
            raw_token
        )

        assert principal.subject == (
            "73078de0-aef9-447f-9271-042cfba47592"
        )

        assert principal.issuer == (
            "http://localhost:8080"
            "/realms/rollingstone-procurement"
        )

        assert "supplier-mcp" in principal.audiences

        assert principal.authorized_party == client_id

        assert principal.token_type == "Bearer"

        assert principal.remaining_lifetime_seconds() > 0

        assert principal.actor_type == ActorType.AI_EMPLOYEE

        print(json.dumps(
            principal.to_security_summary(),
            indent=4,
        ))

        print("PASS: RSA signature verification")
        print("PASS: Trusted issuer validation")
        print("PASS: Expected audience validation")
        print("PASS: Authorized party validation")
        print("PASS: Token expiration validation")
        print("PASS: Access token type validation")
        print("PASS: AI employee identity classification")


        print("\n========== ROLE-BASED AUTHORIZATION ==========")

        assert principal.has_role("supplier.read")

        principal.require_role("supplier.read")

        principal.require_all_roles([
            "supplier.read",
            "inventory.read",
            "procurement.read",
        ])

        assert principal.has_scope(
            "access-supplier-mcp"
        )

        principal.require_scope(
            "access-supplier-mcp"
        )

        print("Granted realm roles:")

        for role in sorted(principal.realm_roles):

            print("  -", role)

        print("PASS: Realm role extraction")
        print("PASS: Required role enforcement")
        print("PASS: Multiple-role authorization")
        print("PASS: Required scope enforcement")


        print("\n========== INSUFFICIENT PERMISSION ==========")

        expect_rejection(
            "Unauthorized supplier.update operation",
            JwtAuthorizationError,
            lambda: validator.authenticate(
                authorization,
                required_roles=["supplier.update"],
            ),
        )

        expect_rejection(
            "Unauthorized procurement.approve operation",
            JwtAuthorizationError,
            lambda: validator.authenticate(
                authorization,
                required_roles=["procurement.approve"],
            ),
        )

        expect_rejection(
            "Unauthorized inventory MCP scope",
            JwtAuthorizationError,
            lambda: validator.authenticate(
                authorization,
                required_scopes=["access-inventory-mcp"],
            ),
        )


        print("\n========== INVALID AUTHORIZATION HEADERS ==========")

        expect_rejection(
            "Missing Authorization header",
            JwtValidationError,
            lambda: validator.authenticate(None),
        )

        expect_rejection(
            "Unsupported authentication scheme",
            JwtValidationError,
            lambda: validator.authenticate(
                "Basic simulated-credentials"
            ),
        )

        expect_rejection(
            "Malformed JWT",
            JwtValidationError,
            lambda: validator.validate_token(
                "invalid.jwt.token"
            ),
        )


        print("\n========== JWT SIGNATURE TAMPERING ==========")

        header_segment, payload_segment, signature_segment = (
            raw_token.split(".")
        )

        padding = "=" * (
            -len(signature_segment) % 4
        )

        signature_bytes = bytearray(
            base64.urlsafe_b64decode(
                signature_segment + padding
            )
        )

        signature_bytes[0] ^= 1

        tampered_signature = (
            base64.urlsafe_b64encode(
                bytes(signature_bytes)
            )
            .decode("ascii")
            .rstrip("=")
        )

        tampered_token = ".".join([
            header_segment,
            payload_segment,
            tampered_signature,
        ])

        expect_rejection(
            "Cryptographically tampered JWT signature",
            JwtValidationError,
            lambda: validator.validate_token(
                tampered_token
            ),
        )


        print("\n========== UNSIGNED JWT REJECTION ==========")

        unsigned_token = jwt.encode(
            {
                "sub": principal.subject,
                "iss": principal.issuer,
                "aud": "supplier-mcp",
                "azp": client_id,
                "typ": "Bearer",
            },
            key="",
            algorithm="none",
        )

        expect_rejection(
            "Unsigned JWT using alg=none",
            JwtValidationError,
            lambda: validator.validate_token(
                unsigned_token
            ),
        )


        print("\n========== JWKS CACHE VALIDATION ==========")

        before = validator.get_statistics()

        assert before["jwks_requests"] == 1

        for _ in range(5):

            validated = validator.validate_token(
                raw_token
            )

            assert validated.subject == principal.subject

        after = validator.get_statistics()

        assert after["jwks_requests"] == 1

        assert (
            after["jwks_cache_hits"]
            >= before["jwks_cache_hits"] + 5
        )

        print(json.dumps(after, indent=4))

        print("PASS: Trusted signing key caching")
        print("PASS: No redundant JWKS HTTP requests")


        print("\n========== AUTHENTICATED EXECUTION CONTEXT ==========")

        authenticated_context = (
            validator.create_authenticated_context(
                principal,
                application_name="supplier-mcp",
                correlation_id=context.correlation_id,
            )
        )

        assert (
            authenticated_context.actor_subject
            == principal.subject
        )

        assert (
            authenticated_context.actor_type
            == ActorType.AI_EMPLOYEE
        )

        assert (
            authenticated_context.correlation_id
            == context.correlation_id
        )

        print(json.dumps(
            authenticated_context.to_dict(),
            indent=4,
        ))

        print("PASS: Authenticated actor propagation")
        print("PASS: Execution correlation propagation")


    print("\n========== INCORRECT AUDIENCE REJECTION ==========")

    with KeycloakJwtValidator(
        factory,
        expected_audience="supplier-api",
    ) as wrong_audience_validator:

        expect_rejection(
            "MCP token rejected by supplier-api audience policy",
            JwtValidationError,
            lambda: wrong_audience_validator.validate_token(
                raw_token
            ),
        )


    print("\n========== UNTRUSTED AUTHORIZED PARTY ==========")

    with KeycloakJwtValidator(
        factory,
        expected_audience="supplier-mcp",
        allowed_authorized_parties={
            "some-other-oauth2-client"
        },
    ) as restricted_validator:

        expect_rejection(
            "Untrusted OAuth2 authorized party",
            JwtValidationError,
            lambda: restricted_validator.validate_token(
                raw_token
            ),
        )


print("\n========== HTTP AUDIT JOURNAL ==========")

events = memory.get_events()

oauth_events = [
    event
    for event in events
    if event.exchange_type == HttpExchangeType.OAUTH2
]

oidc_events = [
    event
    for event in events
    if event.exchange_type == HttpExchangeType.OIDC
]

assert len(oauth_events) == 1
assert len(oidc_events) == 3
assert len(events) == 4

for event in events:

    assert event.status == HttpExchangeStatus.SUCCESS

    assert (
        event.correlation_id
        == "alex-jwt-validation-001"
    )

    print(json.dumps(
        event.to_summary_dict(),
        indent=4,
    ))

print("PASS: Live JWKS retrieval auditing")


print("\n========== CREDENTIAL LEAKAGE VALIDATION ==========")

file_sink = publisher.get_sink("jsonl")

exchange_ids = {
    event.exchange_id
    for event in events
}

persisted = [
    event
    for event in file_sink.read_events()
    if event.exchange_id in exchange_ids
]

assert len(persisted) == 4

journal = json.dumps([
    event.to_audit_dict()
    for event in events + persisted
])

encoded_credentials = base64.b64encode(
    f"{client_id}:{client_secret}".encode()
).decode()

assert client_secret not in journal
assert encoded_credentials not in journal
assert raw_token not in journal

print("PASS: No credentials or raw JWTs in audit journal")


print("\n========== AUDIT PUBLISHER STATISTICS ==========")

statistics = publisher.get_statistics()

print(json.dumps(statistics, indent=4))

assert statistics["published_events"] == 4
assert statistics["failed_events"] == 0

print("PASS: Persistent audit event delivery")

publisher.close()

print("\nALL 29 LIVE JWT SECURITY VALIDATIONS PASSED\n")
PY

python - <<'PY'
import json
import logging
import getpass

from rollingstone_common.execution_context import (
    ActorType,
    create_execution_context,
    execution_scope,
    get_context_headers,
)

from rollingstone_http.audit_engine import HttpAuditEngine
from rollingstone_http.audited_transport import AuditedHttpClientFactory

from rollingstone_governance.event_publisher import (
    create_default_audit_publisher,
)

from rollingstone_security.oauth2_token_client import (
    OAuth2TokenClient,
)

from rollingstone_security.jwt_validator import (
    KeycloakJwtValidator,
    JwtValidationError,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s",
)

ai_secret = getpass.getpass(
    "Enter ai-procurement-employee client secret: "
)

mcp_secret = getpass.getpass(
    "Enter supplier-mcp client secret: "
)

assert ai_secret.strip()
assert mcp_secret.strip()

publisher = create_default_audit_publisher(
    audit_directory="audit",
    application_name="token-exchange-test",
    console_enabled=True,
    file_enabled=True,
    memory_enabled=True,
    durable_write=True,
    fail_on_error=True,
)

memory = publisher.get_sink("memory")

engine = HttpAuditEngine(publisher)

factory = AuditedHttpClientFactory(engine)

context = create_execution_context(
    actor_name="Alex Token Exchange Test",
    actor_type=ActorType.SYSTEM,
    application_name="ai-procurement-employee",
    correlation_id="alex-token-exchange-live-001",
)

supplier_url = (
    "http://localhost:8081/api/v1/suppliers"
)

with execution_scope(context):

    print("\n========== ORIGINAL ACCESS TOKEN ==========")

    with OAuth2TokenClient(
        factory,
        client_id="ai-procurement-employee",
        client_secret=ai_secret,
    ) as ai_client:

        original = ai_client.get_client_credentials_token(
            scope="access-supplier-mcp",
        )

    print("PASS: Alex access token acquired")


    print("\n========== ORIGINAL TOKEN AUTHENTICATION ==========")

    with KeycloakJwtValidator(
        factory,
        expected_audience="supplier-mcp",
        allowed_authorized_parties={
            "ai-procurement-employee"
        },
        ai_employee_clients={
            "ai-procurement-employee"
        },
    ) as mcp_validator:

        principal = mcp_validator.authenticate(
            original.get_authorization_header(),
            required_roles=["supplier.read"],
            required_scopes=["access-supplier-mcp"],
        )

        print(json.dumps(
            principal.to_security_summary(),
            indent=4,
        ))

        print("PASS: Original JWT cryptographically authenticated")
        print("PASS: Supplier MCP authorization enforced")

        mcp_context = (
            mcp_validator.create_authenticated_context(
                principal,
                application_name="supplier-mcp",
                correlation_id=context.correlation_id,
            )
        )


    print("\n========== DIRECT API ACCESS REJECTION ==========")

    with factory.create_httpx_client(
        headers={
            "Accept": "application/json",
            "Accept-Encoding": "identity",
        }
    ) as client:

        response = client.get(
            supplier_url,
            headers={
                **get_context_headers(),
                "Authorization":
                    original.get_authorization_header(),
            },
        )

        print("Direct API HTTP status:", response.status_code)

        assert response.status_code == 401

    print("PASS: Original MCP token rejected by Supplier API")


    with execution_scope(mcp_context):

        print("\n========== STANDARD TOKEN EXCHANGE ==========")

        with OAuth2TokenClient(
            factory,
            client_id="supplier-mcp",
            client_secret=mcp_secret,
        ) as mcp_client:

            exchanged = mcp_client.exchange_token(
                subject_token=original.access_token,
                audience="supplier-api",
            )

            exchange_stats = mcp_client.get_statistics()

            assert exchange_stats["token_exchange_requests"] == 1
            assert exchange_stats["cached_tokens"] == 0

        print("PASS: Live Standard Token Exchange")
        print("PASS: Exchanged token not cached")


        print("\n========== EXCHANGED TOKEN VALIDATION ==========")

        with KeycloakJwtValidator(
            factory,
            expected_audience="supplier-api",
            allowed_authorized_parties={
                "supplier-mcp"
            },
        ) as api_validator:

            exchanged_principal = api_validator.validate_token(
                exchanged.access_token
            )

            print(json.dumps(
                exchanged_principal.to_security_summary(),
                indent=4,
            ))

            assert (
                exchanged_principal.subject
                == principal.subject
            )

            assert set(
                exchanged_principal.audiences
            ) == {"supplier-api"}

            assert (
                exchanged_principal.authorized_party
                == "supplier-mcp"
            )

            assert exchanged_principal.realm_roles == {
                "supplier.read"
            }

            exchanged_principal.require_role(
                "supplier.read"
            )

            print("PASS: Exchanged JWT signature verified")
            print("PASS: Original actor subject preserved")
            print("PASS: Downstream API audience enforced")
            print("PASS: Authorized party changed to supplier-mcp")
            print("PASS: Downstream permissions restricted")

            try:
                api_validator.validate_token(
                    original.access_token
                )
            except JwtValidationError:
                print("PASS: Original token rejected by API validator")
            else:
                raise AssertionError(
                    "Incorrect audience was accepted"
                )


        print("\n========== LIVE SUPPLIER API INVOCATION ==========")

        with factory.create_httpx_client(
            headers={
                "Accept": "application/json",
                "Accept-Encoding": "identity",
            }
        ) as client:

            response = client.get(
                supplier_url,
                headers={
                    **get_context_headers(),
                    "Authorization":
                        exchanged.get_authorization_header(),
                },
            )

            print("Supplier API HTTP status:", response.status_code)

            response.raise_for_status()

            assert response.status_code == 200

            suppliers = response.json()

            print(json.dumps(
                suppliers,
                indent=4,
            ))

        print("PASS: Live authenticated Supplier API invocation")


print("\n========== CORRELATED HTTP AUDIT JOURNAL ==========")

events = memory.get_events()

assert len(events) == 6

for index, event in enumerate(events, start=1):

    assert event.correlation_id == context.correlation_id

    print(
        f"{index:02d} | "
        f"{event.exchange_type.value:10s} | "
        f"{event.status.value:15s} | "
        f"HTTP={event.http_status_code} | "
        f"Duration={event.duration_ms} ms | "
        f"Source={event.source_application} | "
        f"Target={event.target_application}"
    )

exchange_event = events[3]

assert exchange_event.actor_subject == principal.subject

assert exchange_event.actor_type == "AI_EMPLOYEE"

assert exchange_event.source_application == "supplier-mcp"

assert exchange_event.request.headers["authorization"] == (
    "[REDACTED]"
)

fields = {
    item["name"]: item["value"]
    for item in exchange_event.request.body.payload["form_fields"]
}

assert fields["subject_token"] == "[REDACTED]"

assert fields["audience"] == "supplier-api"

assert (
    exchange_event.response.body.payload["access_token"]
    == "[REDACTED]"
)

assert events[-1].actor_subject == principal.subject

assert events[-1].response.body.payload == suppliers

print("PASS: End-to-end execution correlation")
print("PASS: Authenticated actor attribution")
print("PASS: Token exchange credential redaction")
print("PASS: Supplier business payload auditing")


print("\n========== CREDENTIAL LEAKAGE VALIDATION ==========")

file_sink = publisher.get_sink("jsonl")

current_ids = {
    event.exchange_id for event in events
}

persisted = [
    event
    for event in file_sink.read_events()
    if event.exchange_id in current_ids
]

assert len(persisted) == 6

journal = json.dumps([
    event.to_audit_dict()
    for event in events + persisted
])

for secret in (
    ai_secret,
    mcp_secret,
    original.get_access_token(),
    exchanged.get_access_token(),
):

    assert secret not in journal

print("PASS: No raw client secrets or access tokens in audit journal")


print("\n========== AUDIT PUBLISHER STATISTICS ==========")

statistics = publisher.get_statistics()

print(json.dumps(statistics, indent=4))

assert statistics["published_events"] == 6

assert statistics["failed_events"] == 0

print("PASS: Persistent end-to-end audit delivery")

publisher.close()

print("\nLIVE STANDARD TOKEN EXCHANGE VALIDATION PASSED\n")
PY

((.venv) ) binit.datta@C6NWKQ290Y rollingstone-python-foundation % curl -i --max-time 10 \
  -X POST http://127.0.0.1:9001/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H 'X-Correlation-ID: mcp-unauthenticated-test-001' \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/list",
    "params": {}
  }'
HTTP/1.1 401 Unauthorized
date: Mon, 14 Dec 2026 16:19:32 GMT
server: uvicorn
www-authenticate: Bearer realm="supplier-mcp", error="invalid_token"
cache-control: no-store
content-length: 25
content-type: application/json
x-correlation-id: mcp-unauthenticated-test-001

{"error":"invalid_token"}%             

((.venv) ) binit.datta@C6NWKQ290Y rollingstone-python-foundation % 

python - <<'PY'
import asyncio
import getpass
import json
import logging

from mcp import ClientSession

from mcp.client.streamable_http import (
    streamablehttp_client,
)

from rollingstone_common.execution_context import (
    ActorType,
    create_execution_context,
    execution_scope,
    get_context_headers,
)

from rollingstone_http.audit_engine import (
    HttpAuditEngine,
)

from rollingstone_http.audited_transport import (
    AuditedHttpClientFactory,
)

from rollingstone_governance.event_publisher import (
    create_default_audit_publisher,
)

from rollingstone_security.oauth2_token_client import (
    OAuth2TokenClient,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s",
)

client_secret = getpass.getpass(
    "Enter ai-procurement-employee client secret: "
)

assert client_secret.strip()

publisher = create_default_audit_publisher(
    audit_directory="audit",
    application_name="alex-mcp-client-test",
    console_enabled=True,
    file_enabled=True,
    memory_enabled=True,
    durable_write=True,
    fail_on_error=True,
)

memory = publisher.get_sink("memory")

engine = HttpAuditEngine(publisher)

factory = AuditedHttpClientFactory(engine)

context = create_execution_context(
    actor_name="Alex",
    actor_type=ActorType.AI_EMPLOYEE,
    application_name="ai-procurement-employee",
    correlation_id="alex-first-mcp-invocation-001",
)

mcp_url = "http://127.0.0.1:9001/mcp"


async def invoke_mcp(access_token):

    headers = {
        **get_context_headers(),
        "Authorization": f"Bearer {access_token}",
        "Accept-Encoding": "identity",
    }

    print("\n========== MCP CONNECTION ==========")

    print("Server:", mcp_url)
    print("Transport: Streamable HTTP")

    async with streamablehttp_client(

        url=mcp_url,

        headers=headers,

        httpx_client_factory=(
            factory.create_mcp_http_client
        ),

    ) as (
        read_stream,
        write_stream,
        get_session_id,
    ):

        async with ClientSession(
            read_stream,
            write_stream,
        ) as session:

            print("\n========== MCP INITIALIZATION ==========")

            initialized = await session.initialize()

            print(json.dumps(
                initialized.model_dump(
                    mode="json",
                    by_alias=True,
                    exclude_none=True,
                ),
                indent=4,
            ))

            assert initialized.protocolVersion

            print("PASS: MCP protocol negotiation")
            print("PASS: MCP server capability exchange")


            print("\n========== MCP TOOL DISCOVERY ==========")

            discovered = await session.list_tools()

            for tool in discovered.tools:

                print(json.dumps(
                    tool.model_dump(
                        mode="json",
                        by_alias=True,
                        exclude_none=True,
                    ),
                    indent=4,
                ))

            tool_names = [
                tool.name
                for tool in discovered.tools
            ]

            assert "list_suppliers" in tool_names

            print("Discovered tools:", tool_names)

            print("PASS: Actual MCP tools/list invocation")
            print("PASS: Supplier tool discovered")


            print("\n========== MCP TOOL EXECUTION ==========")

            result = await session.call_tool(
                "list_suppliers",
                arguments={},
            )

            print(json.dumps(
                result.model_dump(
                    mode="json",
                    by_alias=True,
                    exclude_none=True,
                ),
                indent=4,
            ))

            assert not result.isError, (
                "MCP tool execution failed"
            )

            print("PASS: Actual MCP tools/call invocation")


            print("\n========== BUSINESS DATA VALIDATION ==========")

            payload = getattr(
                result,
                "structuredContent",
                None,
            )

            if payload is None:

                for item in result.content:

                    if item.type == "text":

                        try:

                            candidate = json.loads(
                                item.text
                            )

                        except json.JSONDecodeError:

                            continue

                        if isinstance(candidate, dict):

                            payload = candidate

                            break

            assert isinstance(payload, dict)

            if (
                "result" in payload
                and isinstance(payload["result"], dict)
            ):

                payload = payload["result"]

            assert payload.get("success") is True

            data = payload["data"]

            suppliers = data["items"]

            assert len(suppliers) == 12
            assert data["totalElements"] == 12

            print("Total suppliers:", data["totalElements"])

            print("\nSupplier Reference Data:\n")

            for supplier in suppliers:

                print(
                    f"{supplier['supplierCode']} | "
                    f"{supplier['legalName']} | "
                    f"{supplier['qualificationStatus']} | "
                    f"{supplier['riskLevel']}"
                )

            print("\nPASS: Live MySQL business data retrieved")
            print("PASS: All 12 suppliers returned through MCP")

            print("\nMCP Session ID:", get_session_id())


try:

    with execution_scope(context):

        print("\n========== ACCESS TOKEN ACQUISITION ==========")

        with OAuth2TokenClient(
            factory,
            client_id="ai-procurement-employee",
            client_secret=client_secret,
        ) as token_client:

            token = token_client.get_client_credentials_token(
                scope="access-supplier-mcp",
            )

            print("Token type:", token.token_type)
            print("Token lifetime:", token.expires_in)
            print("PASS: Keycloak access token acquired")

            asyncio.run(
                invoke_mcp(
                    token.get_access_token()
                )
            )


    print("\n========== MCP HTTP AUDIT JOURNAL ==========")

    events = memory.get_events()

    for index, event in enumerate(events, start=1):

        summary = event.to_summary_dict()

        print(
            f"{index:02d} | "
            f"{event.exchange_type.value:10s} | "
            f"{event.status.value:15s} | "
            f"HTTP={event.http_status_code} | "
            f"Duration={event.duration_ms} ms | "
            f"Target={event.target_application}"
        )

        if event.mcp is not None:

            print("     MCP Method:", event.mcp.method)

            print("     MCP Tool:", event.mcp.tool_name)

    mcp_events = [
        event for event in events
        if event.exchange_type.value == "MCP"
    ]

    print("\nTotal HTTP audit records:", len(events))
    print("MCP HTTP audit records:", len(mcp_events))

    assert len(mcp_events) >= 4


    print("\n========== CORRELATION VALIDATION ==========")

    for event in events:

        assert (
            event.correlation_id
            == context.correlation_id
        )

    print("PASS: Client-side execution correlation")


    print("\n========== CREDENTIAL LEAKAGE VALIDATION ==========")

    file_sink = publisher.get_sink("jsonl")

    current_ids = {
        event.exchange_id
        for event in events
    }

    persisted = [
        event
        for event in file_sink.read_events()
        if event.exchange_id in current_ids
    ]

    assert len(persisted) == len(events)

    journal = json.dumps([
        event.to_audit_dict()
        for event in events + persisted
    ])

    assert client_secret not in journal

    assert token.get_access_token() not in journal

    print("PASS: No raw credentials in client audit journal")
    print("PASS: Persistent client audit records")


    print("\n========== AUDIT PUBLISHER STATISTICS ==========")

    statistics = publisher.get_statistics()

    print(json.dumps(statistics, indent=4))

    assert statistics["failed_events"] == 0

    print("\n==============================================")
    print(" FIRST LIVE MCP INVOCATION VALIDATION PASSED")
    print("==============================================\n")

finally:

    publisher.close()
PY

python - <<'PY'
import asyncio
import getpass
import json
import logging

from mcp import ClientSession

from mcp.client.streamable_http import (
    streamablehttp_client,
)

from rollingstone_common.execution_context import (
    ActorType,
    create_execution_context,
    execution_scope,
    get_context_headers,
)

from rollingstone_http.audit_engine import (
    HttpAuditEngine,
)

from rollingstone_http.audited_transport import (
    AuditedHttpClientFactory,
)

from rollingstone_governance.event_publisher import (
    create_default_audit_publisher,
)

from rollingstone_security.oauth2_token_client import (
    OAuth2TokenClient,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s",
)

client_secret = getpass.getpass(
    "Enter ai-procurement-employee client secret: "
)

assert client_secret.strip()

publisher = create_default_audit_publisher(
    audit_directory="audit",
    application_name="alex-mcp-client-test",
    console_enabled=True,
    file_enabled=True,
    memory_enabled=True,
    durable_write=True,
    fail_on_error=True,
)

memory = publisher.get_sink("memory")

engine = HttpAuditEngine(publisher)

factory = AuditedHttpClientFactory(engine)

context = create_execution_context(
    actor_name="Alex",
    actor_type=ActorType.AI_EMPLOYEE,
    application_name="ai-procurement-employee",
    correlation_id="alex-first-mcp-invocation-001",
)

mcp_url = "http://127.0.0.1:9001/mcp"


async def invoke_mcp(access_token):

    headers = {
        **get_context_headers(),
        "Authorization": f"Bearer {access_token}",
        "Accept-Encoding": "identity",
    }

    print("\n========== MCP CONNECTION ==========")

    print("Server:", mcp_url)
    print("Transport: Streamable HTTP")

    async with streamablehttp_client(

        url=mcp_url,

        headers=headers,

        httpx_client_factory=(
            factory.create_mcp_http_client
        ),

    ) as (
        read_stream,
        write_stream,
        get_session_id,
    ):

        async with ClientSession(
            read_stream,
            write_stream,
        ) as session:

            print("\n========== MCP INITIALIZATION ==========")

            initialized = await session.initialize()

            print(json.dumps(
                initialized.model_dump(
                    mode="json",
                    by_alias=True,
                    exclude_none=True,
                ),
                indent=4,
            ))

            assert initialized.protocolVersion

            print("PASS: MCP protocol negotiation")
            print("PASS: MCP server capability exchange")


            print("\n========== MCP TOOL DISCOVERY ==========")

            discovered = await session.list_tools()

            for tool in discovered.tools:

                print(json.dumps(
                    tool.model_dump(
                        mode="json",
                        by_alias=True,
                        exclude_none=True,
                    ),
                    indent=4,
                ))

            tool_names = [
                tool.name
                for tool in discovered.tools
            ]

            assert "list_suppliers" in tool_names

            print("Discovered tools:", tool_names)

            print("PASS: Actual MCP tools/list invocation")
            print("PASS: Supplier tool discovered")


            print("\n========== MCP TOOL EXECUTION ==========")

            result = await session.call_tool(
                "list_suppliers",
                arguments={},
            )

            print(json.dumps(
                result.model_dump(
                    mode="json",
                    by_alias=True,
                    exclude_none=True,
                ),
                indent=4,
            ))

            assert not result.isError, (
                "MCP tool execution failed"
            )

            print("PASS: Actual MCP tools/call invocation")


            print("\n========== BUSINESS DATA VALIDATION ==========")

            payload = getattr(
                result,
                "structuredContent",
                None,
            )

            if payload is None:

                for item in result.content:

                    if item.type == "text":

                        try:

                            candidate = json.loads(
                                item.text
                            )

                        except json.JSONDecodeError:

                            continue

                        if isinstance(candidate, dict):

                            payload = candidate

                            break

            assert isinstance(payload, dict)

            if (
                "result" in payload
                and isinstance(payload["result"], dict)
            ):

                payload = payload["result"]

            assert payload.get("success") is True

            data = payload["data"]

            suppliers = data["items"]

            assert len(suppliers) == 12
            assert data["totalElements"] == 12

            print("Total suppliers:", data["totalElements"])

            print("\nSupplier Reference Data:\n")

            for supplier in suppliers:

                print(
                    f"{supplier['supplierCode']} | "
                    f"{supplier['legalName']} | "
                    f"{supplier['qualificationStatus']} | "
                    f"{supplier['riskLevel']}"
                )

            print("\nPASS: Live supplier business data retrieved")
            print("PASS: All 12 suppliers returned through MCP")

            print(
                "\nMCP Session ID:",
                "Present" if get_session_id() else "None",
            )


try:

    with execution_scope(context):

        print("\n========== ACCESS TOKEN ACQUISITION ==========")

        with OAuth2TokenClient(
            factory,
            client_id="ai-procurement-employee",
            client_secret=client_secret,
        ) as token_client:

            token = token_client.get_client_credentials_token(
                scope="access-supplier-mcp",
            )

            print("Token type:", token.token_type)
            print("Token lifetime:", token.expires_in)
            print("PASS: Keycloak access token acquired")

            asyncio.run(
                invoke_mcp(
                    token.get_access_token()
                )
            )


    print("\n========== MCP HTTP AUDIT JOURNAL ==========")

    events = memory.get_events()

    for index, event in enumerate(events, start=1):

        print(
            f"{index:02d} | "
            f"{event.exchange_type.value:10s} | "
            f"{event.status.value:15s} | "
            f"HTTP={event.http_status_code} | "
            f"Duration={event.duration_ms} ms | "
            f"Target={event.target_application}"
        )

        if event.mcp is not None:

            print("     MCP Method:", event.mcp.method)

            print("     MCP Tool:", event.mcp.tool_name)

    mcp_events = [
        event for event in events
        if event.exchange_type.value == "MCP"
    ]

    print("\nTotal HTTP audit records:", len(events))
    print("MCP HTTP audit records:", len(mcp_events))

    assert len(mcp_events) >= 4


    print("\n========== CORRELATION VALIDATION ==========")

    for event in events:

        assert (
            event.correlation_id
            == context.correlation_id
        )

    print("PASS: Client-side execution correlation")


    print("\n========== CREDENTIAL LEAKAGE VALIDATION ==========")

    file_sink = publisher.get_sink("jsonl")

    current_ids = {
        event.exchange_id
        for event in events
    }

    persisted = [
        event
        for event in file_sink.read_events()
        if event.exchange_id in current_ids
    ]

    assert len(persisted) == len(events)

    journal = json.dumps([
        event.to_audit_dict()
        for event in events + persisted
    ])

    assert client_secret not in journal

    assert token.get_access_token() not in journal

    print("PASS: No raw credentials in client audit journal")
    print("PASS: Persistent client audit records")


    print("\n========== AUDIT PUBLISHER STATISTICS ==========")

    statistics = publisher.get_statistics()

    print(json.dumps(statistics, indent=4))

    assert statistics["failed_events"] == 0

    print("\n==============================================")
    print(" FIRST LIVE MCP INVOCATION VALIDATION PASSED")
    print("==============================================\n")

finally:

    publisher.close()
PY
claude-sonnet-4-6


((.venv) ) binit.datta@C6NWKQ290Y rollingstone-python-foundation % >....                                                                                                                                                                 

        print(json.dumps(
            publisher.get_statistics(),
            indent=4,
        ))

    finally:

        publisher.close()


if __name__ == "__main__":
    main()
PY

python alex_agent.py
Enter Anthropic API key: 
Enter ai-procurement-employee client secret: 

PASS: MCP access token acquired

========== MCP CONNECTION ==========

Protocol version: 2025-11-25
Server: RollingStone Supplier MCP Server

========== DISCOVERED MCP TOOLS ==========

list_suppliers

========== CLAUDE REASONING ROUND 1 ==========

Stop reason: tool_use
Token usage: {"input_tokens": 828, "output_tokens": 52, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "total_input_tokens": 828, "total_tokens": 880}

========== CLAUDE TOOL DECISION ==========

Selected tool: list_suppliers
Arguments: {}

========== MCP TOOL RESULT ==========

{
    "success": true,
    "data": {
        "items": [
            {
                "supplierCode": "SUP-001",
                "legalName": "Global Industrial Supply",
                "status": "ACTIVE",
                "qualificationStatus": "QUALIFIED",
                "riskLevel": "LOW"
            },
            {
                "supplierCode": "SUP-002",
                "legalName": "Metro Supply Partners",
                "status": "ACTIVE",
                "qualificationStatus": "QUALIFIED",
                "riskLevel": "MEDIUM"
            },
            {
                "supplierCode": "SUP-003",
                "legalName": "Allied Products Group",
                "status": "ACTIVE",
                "qualificationStatus": "QUALIFIED",
                "riskLevel": "MEDIUM"
            },
            {
                "supplierCode": "SUP-004",
                "legalName": "Northstar Packaging",
                "status": "ACTIVE",
                "qualificationStatus": "QUALIFIED",
                "riskLevel": "LOW"
            },
            {
                "supplierCode": "SUP-005",
                "legalName": "Summit Safety Solutions",
                "status": "ACTIVE",
                "qualificationStatus": "QUALIFIED",
                "riskLevel": "LOW"
            },
            {
                "supplierCode": "SUP-006",
                "legalName": "Pacific Warehouse Goods",
                "status": "ACTIVE",
                "qualificationStatus": "QUALIFIED",
                "riskLevel": "MEDIUM"
            },
            {
                "supplierCode": "SUP-007",
                "legalName": "Blue River Industrial",
                "status": "ACTIVE",
                "qualificationStatus": "QUALIFIED",
                "riskLevel": "HIGH"
            },
            {
                "supplierCode": "SUP-008",
                "legalName": "Evergreen Distribution",
                "status": "ACTIVE",
                "qualificationStatus": "CONDITIONAL",
                "riskLevel": "HIGH"
            },
            {
                "supplierCode": "SUP-009",
                "legalName": "Cedar Logistics Supply",
                "status": "ON_HOLD",
                "qualificationStatus": "UNQUALIFIED",
                "riskLevel": "HIGH"
            },
            {
                "supplierCode": "SUP-010",
                "legalName": "Prairie Commercial Products",
                "status": "ACTIVE",
                "qualificationStatus": "QUALIFIED",
                "riskLevel": "LOW"
            },
            {
                "supplierCode": "SUP-011",
                "legalName": "Harbor Packaging Works",
                "status": "INACTIVE",
                "qualificationStatus": "UNQUALIFIED",
                "riskLevel": "HIGH"
            },
            {
                "supplierCode": "SUP-012",
                "legalName": "Atlas Material Solutions",
                "status": "PENDING",
                "qualificationStatus": "UNQUALIFIED",
                "riskLevel": "MEDIUM"
            }
        ],
        "page": 0,
        "size": 20,
        "totalElements": 12,
        "totalPages": 1
    },
    "timestamp": "2026-12-14T16:55:58.013966Z",
    "correlationId": "alex-agent-50a1e6d5-85c5-40fc-8f0e-5c227d5fe34a"
}

========== CLAUDE REASONING ROUND 2 ==========

Stop reason: end_turn
Token usage: {"input_tokens": 1561, "output_tokens": 743, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "total_input_tokens": 1561, "total_tokens": 2304}

========== ALEX'S RESPONSE ==========

Great — I've retrieved all 12 supplier records from our system. Here is my full analysis and recommendations.

---

## ✅ Recommended Suppliers: Active · Qualified · Low-Risk

Based on the retrieved data, **4 suppliers** meet all three criteria simultaneously:

| # | Supplier Code | Legal Name | Status | Qualification | Risk Level |
|---|--------------|------------|--------|---------------|------------|
| 1 | **SUP-001** | **Global Industrial Supply** | ACTIVE | QUALIFIED | LOW |
| 2 | **SUP-004** | **Northstar Packaging** | ACTIVE | QUALIFIED | LOW |
| 3 | **SUP-005** | **Summit Safety Solutions** | ACTIVE | QUALIFIED | LOW |
| 4 | **SUP-010** | **Prairie Commercial Products** | ACTIVE | QUALIFIED | LOW |

---

## 🔍 Why These Four Were Selected

Each recommended supplier satisfies **all three mandatory filters**:

1. **Operational Status: ACTIVE**
Confirms the supplier is currently operational and available for engagement. Non-active suppliers (e.g., INACTIVE, ON_HOLD, PENDING) were excluded as they cannot reliably fulfill procurement obligations right now.

2. **Qualification Status: QUALIFIED**
Confirms the supplier has successfully passed RollingStone's vetting process — covering areas such as compliance, financial stability, and capability assessments. Suppliers with CONDITIONAL or UNQUALIFIED statuses were excluded due to unresolved compliance gaps.

3. **Risk Classification: LOW**
Confirms the supplier presents the least exposure to supply chain disruption, financial instability, or regulatory risk. LOW-risk suppliers offer the greatest assurance of delivery reliability and compliance continuity.

---

## ❌ Why Other Suppliers Were Excluded

| Supplier Code | Legal Name | Reason for Exclusion |
|--------------|------------|----------------------|
| SUP-002 | Metro Supply Partners | Risk Level: MEDIUM |
| SUP-003 | Allied Products Group | Risk Level: MEDIUM |
| SUP-006 | Pacific Warehouse Goods | Risk Level: MEDIUM |
| SUP-007 | Blue River Industrial | Risk Level: HIGH |
| SUP-008 | Evergreen Distribution | Qualification: CONDITIONAL · Risk: HIGH |
| SUP-009 | Cedar Logistics Supply | Status: ON_HOLD · Qualification: UNQUALIFIED · Risk: HIGH |
| SUP-010 | Harbor Packaging Works | Status: INACTIVE · Qualification: UNQUALIFIED · Risk: HIGH |
| SUP-012 | Atlas Material Solutions | Status: PENDING · Qualification: UNQUALIFIED |

---

## 📌 Summary Recommendation

> **Prioritize SUP-001, SUP-004, SUP-005, and SUP-010** for procurement engagements. These suppliers represent the highest-confidence tier in our current database — fully operational, thoroughly vetted, and low-risk. They are best suited for critical or high-value sourcing activities where reliability and compliance are paramount.

Would you like me to drill deeper into any specific supplier, compare categories, or flag any of these for a sourcing action?

========== EXECUTION SUMMARY ==========

LLM calls: 2
MCP tool calls: 1
{
    "model": "claude-sonnet-4-6",
    "request_count": 2,
    "successful_requests": 2,
    "failed_requests": 0,
    "usage": {
        "input_tokens": 2389,
        "output_tokens": 795,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 0,
        "total_input_tokens": 2389,
        "total_tokens": 3184
    },
    "pricing_configured": false,
    "costed_requests": 0,
    "estimated_total_cost_usd": null
}

========== CORRELATED HTTP AUDIT ==========

{
    "exchange_id": "d4751286-0374-4607-91eb-bc7ed10a0953",
    "execution_id": "18f36495-bdc6-48f2-8477-eb1d1f380fa2",
    "correlation_id": "alex-agent-50a1e6d5-85c5-40fc-8f0e-5c227d5fe34a",
    "actor_name": "Alex",
    "source_application": "ai-procurement-employee",
    "target_application": "keycloak",
    "exchange_type": "OAUTH2",
    "direction": "OUTBOUND",
    "method": "POST",
    "url": "http://localhost:8080/realms/rollingstone-procurement/protocol/openid-connect/token",
    "http_status": 200,
    "status": "SUCCESS",
    "duration_ms": 14.373,
    "attempt_number": 1,
    "input_tokens": null,
    "output_tokens": null,
    "total_tokens": null,
    "estimated_cost_usd": null,
    "started_at": "2026-12-14T16:55:56.400884+00:00",
    "completed_at": "2026-12-14T16:55:56.415176+00:00"
}
{
    "exchange_id": "fdd256f8-129c-4269-aa45-cef5e672bc24",
    "execution_id": "18f36495-bdc6-48f2-8477-eb1d1f380fa2",
    "correlation_id": "alex-agent-50a1e6d5-85c5-40fc-8f0e-5c227d5fe34a",
    "actor_name": "Alex",
    "source_application": "ai-procurement-employee",
    "target_application": "supplier-mcp",
    "exchange_type": "MCP",
    "direction": "OUTBOUND",
    "method": "POST",
    "url": "http://127.0.0.1:9001/mcp",
    "http_status": 200,
    "status": "SUCCESS",
    "duration_ms": 13.446,
    "attempt_number": 1,
    "input_tokens": null,
    "output_tokens": null,
    "total_tokens": null,
    "estimated_cost_usd": null,
    "started_at": "2026-12-14T16:55:56.443939+00:00",
    "completed_at": "2026-12-14T16:55:56.457347+00:00"
}
{
    "exchange_id": "e484df36-8b69-4063-9593-8e3ba0c72c8f",
    "execution_id": "18f36495-bdc6-48f2-8477-eb1d1f380fa2",
    "correlation_id": "alex-agent-50a1e6d5-85c5-40fc-8f0e-5c227d5fe34a",
    "actor_name": "Alex",
    "source_application": "ai-procurement-employee",
    "target_application": "supplier-mcp",
    "exchange_type": "MCP",
    "direction": "OUTBOUND",
    "method": "POST",
    "url": "http://127.0.0.1:9001/mcp",
    "http_status": null,
    "status": "FAILED",
    "duration_ms": 1.314,
    "attempt_number": 1,
    "input_tokens": null,
    "output_tokens": null,
    "total_tokens": null,
    "estimated_cost_usd": null,
    "started_at": "2026-12-14T16:55:56.458456+00:00",
    "completed_at": "2026-12-14T16:55:56.459695+00:00"
}
{
    "exchange_id": "4815a83a-ebdd-4050-a70f-d46510a30aa3",
    "execution_id": "18f36495-bdc6-48f2-8477-eb1d1f380fa2",
    "correlation_id": "alex-agent-50a1e6d5-85c5-40fc-8f0e-5c227d5fe34a",
    "actor_name": "Alex",
    "source_application": "ai-procurement-employee",
    "target_application": "supplier-mcp",
    "exchange_type": "MCP",
    "direction": "OUTBOUND",
    "method": "POST",
    "url": "http://127.0.0.1:9001/mcp",
    "http_status": 200,
    "status": "SUCCESS",
    "duration_ms": 2.956,
    "attempt_number": 1,
    "input_tokens": null,
    "output_tokens": null,
    "total_tokens": null,
    "estimated_cost_usd": null,
    "started_at": "2026-12-14T16:55:56.460183+00:00",
    "completed_at": "2026-12-14T16:55:56.463175+00:00"
}
{
    "exchange_id": "d69856a0-29f4-481e-ad5d-45c3dfff9db0",
    "execution_id": "18f36495-bdc6-48f2-8477-eb1d1f380fa2",
    "correlation_id": "alex-agent-50a1e6d5-85c5-40fc-8f0e-5c227d5fe34a",
    "actor_name": "Alex",
    "source_application": "ai-procurement-employee",
    "target_application": "anthropic-claude",
    "exchange_type": "LLM",
    "direction": "OUTBOUND",
    "method": "POST",
    "url": "https://api.anthropic.com/v1/messages",
    "http_status": 200,
    "status": "SUCCESS",
    "duration_ms": 1474.335,
    "attempt_number": 1,
    "input_tokens": 828,
    "output_tokens": 52,
    "total_tokens": 880,
    "estimated_cost_usd": null,
    "started_at": "2026-12-14T16:55:56.467455+00:00",
    "completed_at": "2026-12-14T16:55:57.942707+00:00"
}
{
    "exchange_id": "92adc891-a69d-46ec-86a0-8702b0fbe5bb",
    "execution_id": "18f36495-bdc6-48f2-8477-eb1d1f380fa2",
    "correlation_id": "alex-agent-50a1e6d5-85c5-40fc-8f0e-5c227d5fe34a",
    "actor_name": "Alex",
    "source_application": "ai-procurement-employee",
    "target_application": "supplier-mcp",
    "exchange_type": "MCP",
    "direction": "OUTBOUND",
    "method": "POST",
    "url": "http://127.0.0.1:9001/mcp",
    "http_status": 200,
    "status": "SUCCESS",
    "duration_ms": 58.913,
    "attempt_number": 1,
    "input_tokens": null,
    "output_tokens": null,
    "total_tokens": null,
    "estimated_cost_usd": null,
    "started_at": "2026-12-14T16:55:57.960124+00:00",
    "completed_at": "2026-12-14T16:55:58.019372+00:00"
}
{
    "exchange_id": "6236bd9a-a9fb-4b7f-8ae2-e3421437961e",
    "execution_id": "18f36495-bdc6-48f2-8477-eb1d1f380fa2",
    "correlation_id": "alex-agent-50a1e6d5-85c5-40fc-8f0e-5c227d5fe34a",
    "actor_name": "Alex",
    "source_application": "ai-procurement-employee",
    "target_application": "anthropic-claude",
    "exchange_type": "LLM",
    "direction": "OUTBOUND",
    "method": "POST",
    "url": "https://api.anthropic.com/v1/messages",
    "http_status": 200,
    "status": "SUCCESS",
    "duration_ms": 12987.186,
    "attempt_number": 1,
    "input_tokens": 1561,
    "output_tokens": 743,
    "total_tokens": 2304,
    "estimated_cost_usd": null,
    "started_at": "2026-12-14T16:55:58.023242+00:00",
    "completed_at": "2026-12-14T16:56:11.013671+00:00"
}

========== GOVERNANCE STATISTICS ==========

{
    "enabled": true,
    "fail_on_error": true,
    "registered_sinks": [
        "console",
        "jsonl",
        "memory"
    ],
    "published_events": 7,
    "partially_published_events": 0,
    "failed_events": 0,
    "skipped_events": 0
}
((.venv) ) binit.datta@C6NWKQ290Y rollingstone-python-foundation % 