from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from anthropic import Anthropic
from pydantic import SecretStr

from rollingstone_http.audited_transport import (
    AuditedHttpClientFactory,
)

from rollingstone_common.configuration import (
    get_settings,
)


class AnthropicClientError(RuntimeError):
    pass


@dataclass(frozen=True)
class ClaudePricing:

    input_per_million: Decimal
    output_per_million: Decimal
    cache_write_per_million: Decimal
    cache_read_per_million: Decimal
    currency: str = "USD"


@dataclass
class ClaudeUsage:

    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0

    @property
    def total_input_tokens(self) -> int:

        return (
            self.input_tokens
            + self.cache_creation_input_tokens
            + self.cache_read_input_tokens
        )

    @property
    def total_tokens(self) -> int:

        return (
            self.total_input_tokens
            + self.output_tokens
        )

    def add(self, other: "ClaudeUsage"):

        self.input_tokens += other.input_tokens

        self.output_tokens += other.output_tokens

        self.cache_creation_input_tokens += (
            other.cache_creation_input_tokens
        )

        self.cache_read_input_tokens += (
            other.cache_read_input_tokens
        )

    def calculate_cost(
        self,
        pricing: ClaudePricing,
    ) -> Decimal:

        million = Decimal("1000000")

        return (
            Decimal(self.input_tokens)
            * pricing.input_per_million

            + Decimal(self.output_tokens)
            * pricing.output_per_million

            + Decimal(self.cache_creation_input_tokens)
            * pricing.cache_write_per_million

            + Decimal(self.cache_read_input_tokens)
            * pricing.cache_read_per_million

        ) / million

    def to_dict(self) -> dict:

        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_creation_input_tokens":
                self.cache_creation_input_tokens,
            "cache_read_input_tokens":
                self.cache_read_input_tokens,
            "total_input_tokens": self.total_input_tokens,
            "total_tokens": self.total_tokens,
        }


@dataclass
class ClaudeResponse:

    message_id: str
    model: str
    stop_reason: str | None
    content: list[dict[str, Any]]
    usage: ClaudeUsage
    estimated_cost_usd: Decimal | None = None

    @property
    def text(self) -> str:

        return "\n".join(
            block.get("text", "")
            for block in self.content
            if block.get("type") == "text"
        )

    @property
    def tool_calls(self) -> list[dict[str, Any]]:

        return [
            block
            for block in self.content
            if block.get("type") == "tool_use"
        ]

    @property
    def requires_tool_execution(self) -> bool:

        return bool(self.tool_calls)

    def to_assistant_message(self) -> dict:

        return {
            "role": "assistant",
            "content": self.content,
        }

    def to_summary_dict(self) -> dict:

        return {
            "message_id": self.message_id,
            "model": self.model,
            "stop_reason": self.stop_reason,
            "tool_calls": [
                {
                    "id": call["id"],
                    "name": call["name"],
                    "input": call.get("input", {}),
                }
                for call in self.tool_calls
            ],
            "usage": self.usage.to_dict(),
            "estimated_cost_usd": (
                str(self.estimated_cost_usd)
                if self.estimated_cost_usd is not None
                else None
            ),
        }


class AnthropicClient:
    """
    Shared audited Anthropic Claude client.

    Responsibilities:

    - Claude Messages API invocation
    - Native tool-use support
    - Conversation message handling
    - Token consumption tracking
    - Configurable cost estimation
    - Audited HTTP transport integration
    """

    def __init__(
        self,
        http_client_factory: AuditedHttpClientFactory,
        *,
        api_key: str | SecretStr,
        model: str,
        max_tokens: int = 4096,
        temperature: float = 0.0,
        pricing: ClaudePricing | None = None,
    ):

        self.settings = get_settings()

        if isinstance(api_key, SecretStr):

            api_key = api_key.get_secret_value()

        if not api_key.strip():

            raise AnthropicClientError(
                "Anthropic API key is required"
            )

        if not model.strip():

            raise AnthropicClientError(
                "Claude model ID is required"
            )

        self.model = model

        self.max_tokens = max_tokens

        self.temperature = temperature

        self.pricing = pricing

        self.total_usage = ClaudeUsage()

        self.total_estimated_cost = Decimal("0")

        self.request_count = 0

        self.successful_requests = 0

        self.failed_requests = 0

        self.costed_requests = 0

        self.closed = False

        self._http_client = (
            http_client_factory.create_httpx2_client(
                headers={
                    "Accept-Encoding": "identity",
                },
                follow_redirects=False,
            )
        )

        try:

            self._client = Anthropic(

                api_key=api_key,

                base_url=str(
                    self.settings.anthropic_base_url
                ),

                http_client=self._http_client,

                timeout=120.0,

                max_retries=0,
            )

        except Exception:

            self._http_client.close()

            raise

    def __enter__(self):

        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ):

        self.close()

    def create_message(
        self,
        *,
        messages: list[dict[str, Any]],
        system_prompt: str | None = None,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: dict[str, Any] | None = None,
    ) -> ClaudeResponse:

        if self.closed:

            raise AnthropicClientError(
                "Anthropic client is closed"
            )

        if not messages:

            raise AnthropicClientError(
                "Conversation messages are required"
            )

        request = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": messages,
        }

        if system_prompt:

            request["system"] = system_prompt

        if tools:

            request["tools"] = tools

            request["tool_choice"] = (
                tool_choice or {"type": "auto"}
            )

        self.request_count += 1

        try:

            response = self._client.messages.create(
                **request
            )

            provider_usage = response.usage

            usage = ClaudeUsage(

                input_tokens=(
                    getattr(
                        provider_usage,
                        "input_tokens",
                        0,
                    ) or 0
                ),

                output_tokens=(
                    getattr(
                        provider_usage,
                        "output_tokens",
                        0,
                    ) or 0
                ),

                cache_creation_input_tokens=(
                    getattr(
                        provider_usage,
                        "cache_creation_input_tokens",
                        0,
                    ) or 0
                ),

                cache_read_input_tokens=(
                    getattr(
                        provider_usage,
                        "cache_read_input_tokens",
                        0,
                    ) or 0
                ),
            )

            content = [

                block.model_dump(
                    mode="json",
                    exclude_none=True,
                )

                for block in response.content
            ]

            estimated_cost = None

            if self.pricing is not None:

                estimated_cost = usage.calculate_cost(
                    self.pricing
                )

                self.total_estimated_cost += (
                    estimated_cost
                )

                self.costed_requests += 1

            self.total_usage.add(usage)

            self.successful_requests += 1

            return ClaudeResponse(

                message_id=response.id,

                model=response.model,

                stop_reason=response.stop_reason,

                content=content,

                usage=usage,

                estimated_cost_usd=estimated_cost,
            )

        except Exception as error:

            self.failed_requests += 1

            status_code = getattr(
                error,
                "status_code",
                None,
            )

            message = (
                "Anthropic API invocation failed: "
                f"{type(error).__name__}"
            )

            if status_code is not None:

                message += f" HTTP {status_code}"

            raise AnthropicClientError(
                message
            ) from error

    def ask(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
    ) -> ClaudeResponse:

        return self.create_message(

            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],

            system_prompt=system_prompt,
        )

    def get_statistics(self) -> dict:

        return {
            "model": self.model,
            "request_count": self.request_count,
            "successful_requests":
                self.successful_requests,
            "failed_requests":
                self.failed_requests,
            "usage":
                self.total_usage.to_dict(),
            "pricing_configured":
                self.pricing is not None,
            "costed_requests":
                self.costed_requests,
            "estimated_total_cost_usd": (
                str(self.total_estimated_cost)
                if self.pricing is not None
                else None
            ),
        }

    def close(self):

        if self.closed:

            return

        self.closed = True

        self._client.close()