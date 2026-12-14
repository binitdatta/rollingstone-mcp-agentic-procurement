import time

from threading import RLock

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
)

from rollingstone_common.configuration import (
    get_settings,
)

from rollingstone_common.execution_context import (
    get_context_headers,
)

from rollingstone_http.audited_transport import (
    AuditedHttpClientFactory,
)


# =========================================================
# OAuth2 Grant Types
# =========================================================

CLIENT_CREDENTIALS_GRANT = (
    "client_credentials"
)

TOKEN_EXCHANGE_GRANT = (
    "urn:ietf:params:oauth:grant-type:token-exchange"
)

ACCESS_TOKEN_TYPE = (
    "urn:ietf:params:oauth:token-type:access_token"
)


# =========================================================
# OAuth2 Exceptions
# =========================================================

class OAuth2TokenError(RuntimeError):
    """
    Raised when an OAuth2 token request fails.

    Exception messages must never contain credentials
    or raw access tokens.
    """


class OAuth2ConfigurationError(OAuth2TokenError):
    """
    Raised when OAuth2 client configuration is invalid.
    """


# =========================================================
# OAuth2 Token Response Model
# =========================================================

class OAuth2TokenResponse(BaseModel):

    model_config = ConfigDict(
        extra="ignore",
        frozen=True,
    )

    access_token: SecretStr

    token_type: str = "Bearer"

    expires_in: int = Field(
        gt=0,
    )

    refresh_token: SecretStr | None = None

    refresh_expires_in: int | None = Field(
        default=None,
        ge=0,
    )

    scope: str | None = None

    issued_token_type: str | None = None

    session_state: str | None = Field(
        default=None,
        repr=False,
    )

    not_before_policy: int | None = Field(
        default=None,
        alias="not-before-policy",
    )

    def get_access_token(self) -> str:

        return self.access_token.get_secret_value()

    def get_authorization_header(self) -> str:

        return (
            f"Bearer {self.get_access_token()}"
        )


# =========================================================
# Cached OAuth2 Token
# =========================================================

class CachedOAuth2Token(BaseModel):

    model_config = ConfigDict(
        frozen=True,
    )

    token: OAuth2TokenResponse

    obtained_at_monotonic: float

    expires_at_monotonic: float

    def remaining_seconds(self) -> float:

        return max(
            0.0,
            self.expires_at_monotonic
            - time.monotonic(),
        )

    def is_valid(
        self,
        refresh_buffer_seconds: float = 30,
    ) -> bool:

        return (
            self.remaining_seconds()
            > refresh_buffer_seconds
        )


# =========================================================
# OAuth2 Token Client
# =========================================================

class OAuth2TokenClient:
    """
    Reusable audited OAuth2 token client for Keycloak.

    Supports:

    - Client Credentials Grant
    - Standard OAuth2 Token Exchange
    - HTTP Basic client authentication
    - Expiration-aware client credentials caching
    - Execution correlation propagation
    - Sanitized HTTP auditing

    Each instance represents one confidential OAuth2 client.
    """

    def __init__(
        self,
        http_client_factory: AuditedHttpClientFactory,
        *,
        client_id: str,
        client_secret: str | SecretStr,
        issuer_uri: str | None = None,
        refresh_buffer_seconds: float = 30,
        max_cached_tokens: int = 100,
    ) -> None:

        self.settings = get_settings()

        self.http_client_factory = (
            http_client_factory
        )

        if not client_id.strip():

            raise OAuth2ConfigurationError(
                "OAuth2 client ID is required"
            )

        self.client_id = client_id

        self.client_secret = (

            client_secret

            if isinstance(
                client_secret,
                SecretStr,
            )

            else SecretStr(client_secret)
        )

        if not self.client_secret.get_secret_value():

            raise OAuth2ConfigurationError(
                "OAuth2 client secret is required"
            )

        if refresh_buffer_seconds < 0:

            raise OAuth2ConfigurationError(
                "Refresh buffer cannot be negative"
            )

        if max_cached_tokens <= 0:

            raise OAuth2ConfigurationError(
                "Token cache size must be positive"
            )

        self.issuer_uri = (

            issuer_uri

            or (
                f"{self.settings.keycloak_base_url.rstrip('/')}"
                f"/realms/{self.settings.keycloak_realm}"
            )

        ).rstrip("/")

        self.token_endpoint = (

            f"{self.issuer_uri}"
            "/protocol/openid-connect/token"
        )

        self.refresh_buffer_seconds = (
            refresh_buffer_seconds
        )

        self.max_cached_tokens = (
            max_cached_tokens
        )

        self._cache: dict[
            str,
            CachedOAuth2Token
        ] = {}

        self._lock = RLock()

        self._closed = False

        self._cache_hits = 0

        self._cache_misses = 0

        self._token_requests = 0

        self._token_exchange_requests = 0

        self._failed_requests = 0

        self._http_client = (

            self.http_client_factory.create_httpx_client(

                headers={

                    "Accept": "application/json",

                    "Accept-Encoding": "identity",
                },

                follow_redirects=False,
            )
        )

    # =====================================================
    # Context Manager Support
    # =====================================================

    def __enter__(self):

        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ):

        self.close()

    def _ensure_open(self) -> None:

        if self._closed:

            raise OAuth2TokenError(
                "OAuth2 token client is closed"
            )

    # =====================================================
    # Scope Normalization
    # =====================================================

    @staticmethod
    def normalize_scope(
        scope: str | list[str] | tuple[str, ...] | None,
    ) -> str:

        if scope is None:

            return ""

        if isinstance(scope, str):

            values = scope.split()

        else:

            values = [

                item

                for entry in scope

                for item in entry.split()
            ]

        return " ".join(
            sorted(set(values))
        )

    # =====================================================
    # Internal Token Endpoint Invocation
    # =====================================================

    def _request_token(
        self,
        form_data: dict[str, str],
    ) -> OAuth2TokenResponse:

        self._ensure_open()

        self._token_requests += 1

        headers = {

            "Accept": "application/json",

            "Accept-Encoding": "identity",

            **get_context_headers(),
        }

        try:

            response = self._http_client.post(

                self.token_endpoint,

                data=form_data,

                headers=headers,

                auth=(

                    self.client_id,

                    self.client_secret.get_secret_value(),
                ),
            )

        except Exception as error:

            self._failed_requests += 1

            raise OAuth2TokenError(

                "OAuth2 token endpoint invocation failed: "

                f"{type(error).__name__}"

            ) from None

        if response.status_code != 200:

            self._failed_requests += 1

            raise OAuth2TokenError(

                f"OAuth2 token request rejected: "

                f"HTTP {response.status_code}"
            )

        try:

            token = OAuth2TokenResponse.model_validate(
                response.json()
            )

            if token.token_type.lower() != "bearer":

                raise ValueError(
                    "Unsupported token type"
                )

            if not token.get_access_token().strip():

                raise ValueError(
                    "Empty access token"
                )

            return token

        except Exception:

            self._failed_requests += 1

            raise OAuth2TokenError(

                "Invalid OAuth2 token response"

            ) from None

    # =====================================================
    # Client Credentials Grant
    # =====================================================

    def get_client_credentials_token(
        self,
        *,
        scope: str | list[str] | tuple[str, ...] | None = None,
        force_refresh: bool = False,
        use_cache: bool = True,
    ) -> OAuth2TokenResponse:
        """
        Obtain an access token representing this
        confidential OAuth2 client's service account.

        Keycloak optional client scopes determine
        the requested MCP audience.
        """

        normalized_scope = self.normalize_scope(
            scope
        )

        cache_key = normalized_scope

        with self._lock:

            self._ensure_open()

            self._remove_expired_tokens()

            if use_cache and not force_refresh:

                cached = self._cache.get(
                    cache_key
                )

                if (

                    cached is not None

                    and cached.is_valid(
                        self.refresh_buffer_seconds
                    )
                ):

                    self._cache_hits += 1

                    return cached.token

            self._cache_misses += 1

            form_data = {

                "grant_type":
                    CLIENT_CREDENTIALS_GRANT,
            }

            if normalized_scope:

                form_data["scope"] = (
                    normalized_scope
                )

            started_at = time.monotonic()

            token = self._request_token(
                form_data
            )

            if use_cache:

                if (

                    cache_key not in self._cache

                    and len(self._cache)
                    >= self.max_cached_tokens
                ):

                    oldest_key = min(

                        self._cache,

                        key=lambda key: (
                            self._cache[key]
                            .obtained_at_monotonic
                        ),
                    )

                    self._cache.pop(
                        oldest_key,
                        None,
                    )

                self._cache[cache_key] = (
                    CachedOAuth2Token(

                        token=token,

                        obtained_at_monotonic=(
                            started_at
                        ),

                        expires_at_monotonic=(

                            started_at
                            + token.expires_in
                        ),
                    )
                )

            return token

    # =====================================================
    # Standard OAuth2 Token Exchange
    # =====================================================

    def exchange_token(
        self,
        *,
        subject_token: str | SecretStr,
        audience: str,
        scope: str | list[str] | tuple[str, ...] | None = None,
    ) -> OAuth2TokenResponse:
        """
        Exchange an incoming access token for a new
        access token intended for a downstream API.

        This method must only be called after the
        incoming subject token has been authenticated
        and authorized by the MCP server.

        Exchanged tokens are deliberately not cached.
        """

        if isinstance(
            subject_token,
            SecretStr,
        ):

            subject_token = (
                subject_token.get_secret_value()
            )

        if not subject_token.strip():

            raise OAuth2TokenError(
                "Subject token is required"
            )

        if not audience.strip():

            raise OAuth2TokenError(
                "Target audience is required"
            )

        form_data = {

            "grant_type":
                TOKEN_EXCHANGE_GRANT,

            "subject_token":
                subject_token,

            "subject_token_type":
                ACCESS_TOKEN_TYPE,

            "requested_token_type":
                ACCESS_TOKEN_TYPE,

            "audience":
                audience,
        }

        normalized_scope = self.normalize_scope(
            scope
        )

        if normalized_scope:

            form_data["scope"] = normalized_scope

        with self._lock:

            self._ensure_open()

            self._token_exchange_requests += 1

            return self._request_token(
                form_data
            )

    # =====================================================
    # Token Cache Management
    # =====================================================

    def _remove_expired_tokens(self) -> None:

        expired_keys = [

            key

            for key, value in self._cache.items()

            if not value.is_valid(
                self.refresh_buffer_seconds
            )
        ]

        for key in expired_keys:

            self._cache.pop(
                key,
                None,
            )

    def invalidate_cached_token(
        self,
        *,
        scope: str | list[str] | tuple[str, ...] | None = None,
    ) -> None:

        cache_key = self.normalize_scope(
            scope
        )

        with self._lock:

            self._cache.pop(
                cache_key,
                None,
            )

    def clear_cache(self) -> None:

        with self._lock:

            self._cache.clear()

    # =====================================================
    # Safe Diagnostic Statistics
    # =====================================================

    def get_statistics(self) -> dict:

        with self._lock:

            self._remove_expired_tokens()

            return {

                "client_id":
                    self.client_id,

                "token_endpoint":
                    self.token_endpoint,

                "cached_tokens":
                    len(self._cache),

                "cache_hits":
                    self._cache_hits,

                "cache_misses":
                    self._cache_misses,

                "token_requests":
                    self._token_requests,

                "token_exchange_requests":
                    self._token_exchange_requests,

                "failed_requests":
                    self._failed_requests,

                "cached_scopes":
                    sorted(self._cache.keys()),

                "closed":
                    self._closed,
            }

    # =====================================================
    # Resource Cleanup
    # =====================================================

    def close(self) -> None:

        with self._lock:

            if self._closed:

                return

            self._closed = True

            self._cache.clear()

            self._http_client.close()