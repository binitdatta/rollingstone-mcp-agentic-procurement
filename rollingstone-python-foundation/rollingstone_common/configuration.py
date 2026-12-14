from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class PlatformSettings(BaseSettings):
    """
    Shared enterprise configuration for RollingStone AI applications,
    MCP servers, security, HTTP auditing and AI governance.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="ROLLINGSTONE_",
        case_sensitive=False,
        extra="ignore",
    )

    # ---------------------------------------------------------
    # Application Configuration
    # ---------------------------------------------------------

    application_name: str = "rollingstone-python-platform"
    application_version: str = "0.1.0"

    environment: Literal[
        "local", "development", "test", "production"
    ] = "local"

    log_level: str = "INFO"

    # ---------------------------------------------------------
    # Keycloak / OAuth2 / OIDC Configuration
    # ---------------------------------------------------------

    keycloak_base_url: str = "http://localhost:8080"
    keycloak_realm: str = "rollingstone-procurement"

    oauth_client_id: str = ""
    oauth_client_secret: SecretStr | None = None

    jwt_algorithm: str = "RS256"
    jwt_expected_audience: str = ""
    jwt_clock_skew_seconds: int = 30

    jwks_cache_ttl_seconds: int = 300
    token_refresh_buffer_seconds: int = 30

    # ---------------------------------------------------------
    # Spring Boot REST API Configuration
    # ---------------------------------------------------------

    supplier_api_url: str = "http://localhost:8081"
    inventory_api_url: str = "http://localhost:8082"
    procurement_api_url: str = "http://localhost:8083"
    receiving_api_url: str = "http://localhost:8084"
    governance_api_url: str = "http://localhost:8085"

    supplier_api_audience: str = "supplier-api"
    inventory_api_audience: str = "inventory-api"
    procurement_api_audience: str = "procurement-api"
    receiving_api_audience: str = "receiving-api"
    governance_api_audience: str = "governance-api"

    # ---------------------------------------------------------
    # MCP Server Configuration
    # ---------------------------------------------------------

    mcp_host: str = "127.0.0.1"
    mcp_port: int = 9001
    mcp_path: str = "/mcp"

    mcp_transport: Literal["streamable-http"] = "streamable-http"

    supplier_mcp_url: str = "http://localhost:9001/mcp"
    inventory_mcp_url: str = "http://localhost:9002/mcp"
    procurement_mcp_url: str = "http://localhost:9003/mcp"
    receiving_mcp_url: str = "http://localhost:9004/mcp"

    supplier_mcp_audience: str = "supplier-mcp"
    inventory_mcp_audience: str = "inventory-mcp"
    procurement_mcp_audience: str = "procurement-mcp"
    receiving_mcp_audience: str = "receiving-mcp"

    # ---------------------------------------------------------
    # Anthropic Claude Configuration
    # ---------------------------------------------------------

    anthropic_api_key: SecretStr | None = None
    anthropic_base_url: str = "https://api.anthropic.com"

    anthropic_model: str = ""
    anthropic_max_tokens: int = Field(default=4096, gt=0)
    anthropic_temperature: float = Field(default=0.0, ge=0, le=1)
    anthropic_timeout_seconds: float = 120.0
    anthropic_max_retries: int = Field(default=2, ge=0)

    # ---------------------------------------------------------
    # HTTP Client Configuration
    # ---------------------------------------------------------

    http_connect_timeout_seconds: float = 10.0
    http_read_timeout_seconds: float = 60.0
    http_write_timeout_seconds: float = 30.0
    http_pool_timeout_seconds: float = 10.0

    http_max_connections: int = 50
    http_max_keepalive_connections: int = 20

    http_verify_tls: bool = True
    http_max_retries: int = Field(default=2, ge=0)

    # ---------------------------------------------------------
    # HTTP Audit Configuration
    # ---------------------------------------------------------

    http_audit_enabled: bool = True

    audit_request_headers: bool = True
    audit_response_headers: bool = True

    audit_request_payload: bool = True
    audit_response_payload: bool = True

    audit_http_errors: bool = True
    audit_http_retries: bool = True

    audit_mcp_protocol_messages: bool = True
    audit_mcp_tool_arguments: bool = True
    audit_mcp_tool_results: bool = True

    audit_llm_requests: bool = True
    audit_llm_responses: bool = True
    audit_llm_token_usage: bool = True
    audit_llm_cost: bool = True

    audit_max_payload_bytes: int = Field(
        default=10 * 1024 * 1024,
        gt=0,
    )

    audit_redact_sensitive_data: Literal[True] = True

    audit_sensitive_headers: tuple[str, ...] = (
        "authorization",
        "proxy-authorization",
        "x-api-key",
        "api-key",
        "cookie",
        "set-cookie",
    )

    audit_sensitive_fields: tuple[str, ...] = (
        "password",
        "client_secret",
        "access_token",
        "refresh_token",
        "subject_token",
        "actor_token",
        "id_token",
        "api_key",
        "secret",
        "private_key",
    )

    # ---------------------------------------------------------
    # AI Governance Configuration
    # ---------------------------------------------------------

    governance_enabled: bool = True

    governance_db_host: str = "localhost"
    governance_db_port: int = 3306
    governance_db_name: str = "ai_governance_db"

    governance_db_user: str = ""
    governance_db_password: SecretStr | None = None

    governance_db_pool_size: int = 5
    governance_audit_retention_days: int = 90

    # ---------------------------------------------------------
    # AI Execution Budget Configuration
    # ---------------------------------------------------------

    ai_budget_enforcement_enabled: bool = True

    ai_max_cost_per_execution_usd: Decimal = Field(
        default=Decimal("0.50"),
        gt=0,
    )

    ai_max_daily_cost_usd: Decimal = Field(
        default=Decimal("10.00"),
        gt=0,
    )

    ai_max_llm_calls_per_execution: int = Field(
        default=20,
        gt=0,
    )

    ai_max_tool_calls_per_execution: int = Field(
        default=50,
        gt=0,
    )

    ai_max_execution_seconds: int = 300

    # ---------------------------------------------------------
    # Distributed Tracing Configuration
    # ---------------------------------------------------------

    tracing_enabled: bool = True

    trace_sample_rate: float = Field(
        default=1.0,
        ge=0,
        le=1,
    )

    otlp_export_enabled: bool = False

    correlation_header: str = "X-Correlation-ID"

    # ---------------------------------------------------------
    # Computed Keycloak Endpoints
    # ---------------------------------------------------------

    @property
    def keycloak_issuer(self) -> str:
        return (
            f"{self.keycloak_base_url.rstrip('/')}"
            f"/realms/{self.keycloak_realm}"
        )

    @property
    def keycloak_token_endpoint(self) -> str:
        return (
            f"{self.keycloak_issuer}"
            "/protocol/openid-connect/token"
        )

    @property
    def keycloak_jwks_endpoint(self) -> str:
        return (
            f"{self.keycloak_issuer}"
            "/protocol/openid-connect/certs"
        )

    @property
    def keycloak_discovery_endpoint(self) -> str:
        return (
            f"{self.keycloak_issuer}"
            "/.well-known/openid-configuration"
        )

    @property
    def keycloak_introspection_endpoint(self) -> str:
        return (
            f"{self.keycloak_issuer}"
            "/protocol/openid-connect/token/introspect"
        )

    @property
    def keycloak_revocation_endpoint(self) -> str:
        return (
            f"{self.keycloak_issuer}"
            "/protocol/openid-connect/revoke"
        )


@lru_cache(maxsize=1)
def get_settings() -> PlatformSettings:
    """
    Return a cached, process-wide configuration instance.
    """
    return PlatformSettings()