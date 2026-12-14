from dotenv import load_dotenv
from pathlib import Path

load_dotenv(Path(__file__).resolve().parent / '.env')

import getpass
import json
import os
from uuid import uuid4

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

from rollingstone_llm.anthropic_client import AnthropicClient

api_key = (
    os.environ.get("ANTHROPIC_API_KEY")
    or getpass.getpass("Enter Anthropic API key: ")
).strip()

model = (
    os.environ.get("ANTHROPIC_MODEL")
    or input("Enter Claude API model ID: ")
).strip()

assert api_key, "API key is required"
assert model, "Model ID is required"

publisher = create_default_audit_publisher(
    audit_directory="audit",
    application_name="alex-claude-test",
    console_enabled=True,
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
    application_name="ai-procurement-employee",
    correlation_id=f"alex-claude-{uuid4()}",
)

try:
    with execution_scope(context):
        with AnthropicClient(
            factory,
            api_key=api_key,
            model=model,
            max_tokens=512,
            temperature=0.0,
        ) as claude:

            response = claude.ask(
                "Explain in three sentences why procurement "
                "should prioritize active, qualified, "
                "low-risk suppliers."
            )

            print("\n========== CLAUDE RESPONSE ==========\n")
            print(response.text)

            print("\nModel:", response.model)

            print("\n========== TOKEN USAGE ==========\n")
            print(json.dumps(response.usage.to_dict(), indent=4))

            print("\nPASS: Live Claude API invocation")

    print("\n========== HTTP AUDIT ==========\n")

    for event in publisher.get_sink("memory").get_events():
        print(json.dumps(event.to_summary_dict(), indent=4))

finally:
    publisher.close()
