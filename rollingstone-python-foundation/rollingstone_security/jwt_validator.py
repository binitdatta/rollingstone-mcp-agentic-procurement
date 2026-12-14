import time

from collections.abc import Iterable
from datetime import datetime, timezone
from threading import RLock
from typing import Any

import jwt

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
    ActorType,
    create_execution_context,
    get_context_headers,
)

from rollingstone_http.audited_transport import (
    AuditedHttpClientFactory,
)


# =========================================================
# Security Exceptions
# =========================================================

class JwtValidationError(RuntimeError):
    """
    Authentication failure.

    Normally mapped to HTTP 401.
    """


class JwtAuthorizationError(RuntimeError):
    """
    Authenticated principal lacks required permissions.

    Normally mapped to HTTP 403.
    """


class JwksRetrievalError(RuntimeError):
    """
    Trusted signing keys could not be retrieved.

    Normally mapped to HTTP 503.
    """


class JwtConfigurationError(RuntimeError):
    """
    Invalid JWT resource server configuration.
    """


# =========================================================
# Authenticated Security Principal
# =========================================================

class AuthenticatedPrincipal(BaseModel):
    """
    Represents an authenticated identity established
    exclusively from a cryptographically validated JWT.
    """

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
    )

    subject: str

    issuer: str

    audiences: tuple[str, ...]

    authorized_party: str | None = None

    preferred_username: str | None = None

    display_name: str | None = None

    token_id: str | None = None

    token_type: str | None = None

    issued_at: datetime

    expires_at: datetime

    not_before: datetime | None = None

    realm_roles: frozenset[str] = Field(
        default_factory=frozenset
    )

    client_roles: dict[str, frozenset[str]] = Field(
        default_factory=dict
    )

    scopes: frozenset[str] = Field(
        default_factory=frozenset
    )

    actor_type: ActorType = ActorType.HUMAN

    # =====================================================
    # Authorization Helpers
    # =====================================================

    def has_role(
        self,
        role: str,
    ) -> bool:

        return role in self.realm_roles

    def has_all_roles(
        self,
        roles: Iterable[str],
    ) -> bool:

        return set(roles).issubset(
            self.realm_roles
        )

    def has_any_role(
        self,
        roles: Iterable[str],
    ) -> bool:

        return bool(
            set(roles).intersection(
                self.realm_roles
            )
        )

    def has_client_role(
        self,
        client_id: str,
        role: str,
    ) -> bool:

        return role in self.client_roles.get(
            client_id,
            frozenset(),
        )

    def has_scope(
        self,
        scope: str,
    ) -> bool:

        return scope in self.scopes

    def require_role(
        self,
        role: str,
    ) -> None:

        if not self.has_role(role):

            raise JwtAuthorizationError(
                f"Required role not granted: {role}"
            )

    def require_all_roles(
        self,
        roles: Iterable[str],
    ) -> None:

        missing_roles = (
            set(roles) - self.realm_roles
        )

        if missing_roles:

            raise JwtAuthorizationError(
                "Required roles not granted: "
                + ", ".join(sorted(missing_roles))
            )

    def require_any_role(
        self,
        roles: Iterable[str],
    ) -> None:

        if not self.has_any_role(roles):

            raise JwtAuthorizationError(
                "None of the required roles are granted"
            )

    def require_scope(
        self,
        scope: str,
    ) -> None:

        if not self.has_scope(scope):

            raise JwtAuthorizationError(
                f"Required scope not granted: {scope}"
            )

    # =====================================================
    # Identity Helpers
    # =====================================================

    @property
    def actor_name(self) -> str:

        return (
            self.display_name
            or self.preferred_username
            or self.authorized_party
            or self.subject
        )

    def remaining_lifetime_seconds(self) -> float:

        return max(
            0.0,
            (
                self.expires_at
                - datetime.now(timezone.utc)
            ).total_seconds(),
        )

    # =====================================================
    # Safe Security Diagnostics
    # =====================================================

    def to_security_summary(self) -> dict[str, Any]:

        return {

            "subject": self.subject,

            "issuer": self.issuer,

            "audiences": list(self.audiences),

            "authorized_party":
                self.authorized_party,

            "actor_name": self.actor_name,

            "actor_type": self.actor_type.value,

            "issued_at":
                self.issued_at.isoformat(),

            "expires_at":
                self.expires_at.isoformat(),

            "realm_roles":
                sorted(self.realm_roles),

            "client_roles": {

                client: sorted(roles)

                for client, roles
                in self.client_roles.items()
            },

            "scopes": sorted(self.scopes),

            "remaining_lifetime_seconds": round(
                self.remaining_lifetime_seconds(),
                3,
            ),
        }


# =========================================================
# Keycloak JWT Resource Server Validator
# =========================================================

class KeycloakJwtValidator:
    """
    Audited OAuth2 Resource Server JWT validator.

    Security properties:

    - Explicit trusted issuer
    - Explicit expected audience
    - RS256 algorithm allowlist
    - Trusted Keycloak JWKS endpoint
    - Signing-key caching and rotation
    - Required access token claims
    - Authorized-party restrictions
    - Realm and client role enforcement

    Never retrieves signing keys from URLs supplied
    by an incoming JWT.
    """

    def __init__(
        self,
        http_client_factory: AuditedHttpClientFactory,
        *,
        expected_audience: str,
        issuer_uri: str | None = None,
        allowed_authorized_parties: Iterable[str] | None = None,
        ai_employee_clients: Iterable[str] | None = None,
        clock_skew_seconds: int = 30,
        jwks_cache_ttl_seconds: int = 300,
        jwks_refresh_cooldown_seconds: int = 10,
        max_token_length: int = 32768,
    ) -> None:

        self.settings = get_settings()

        if not expected_audience.strip():

            raise JwtConfigurationError(
                "Expected JWT audience is required"
            )

        if clock_skew_seconds < 0:

            raise JwtConfigurationError(
                "Clock skew cannot be negative"
            )

        if jwks_cache_ttl_seconds <= 0:

            raise JwtConfigurationError(
                "JWKS cache TTL must be positive"
            )

        if jwks_refresh_cooldown_seconds < 0:

            raise JwtConfigurationError(
                "JWKS refresh cooldown cannot be negative"
            )

        if max_token_length <= 0:

            raise JwtConfigurationError(
                "Maximum token length must be positive"
            )

        self.expected_audience = expected_audience

        self.issuer_uri = (

            issuer_uri

            or (
                f"{self.settings.keycloak_base_url.rstrip('/')}"
                f"/realms/{self.settings.keycloak_realm}"
            )

        ).rstrip("/")

        self.jwks_uri = (

            f"{self.issuer_uri}"

            "/protocol/openid-connect/certs"
        )

        self.allowed_algorithms = (
            "RS256",
        )

        self.allowed_authorized_parties = (

            frozenset(allowed_authorized_parties)

            if allowed_authorized_parties is not None

            else None
        )

        self.ai_employee_clients = frozenset(
            ai_employee_clients or ()
        )

        self.clock_skew_seconds = (
            clock_skew_seconds
        )

        self.jwks_cache_ttl_seconds = (
            jwks_cache_ttl_seconds
        )

        self.jwks_refresh_cooldown_seconds = (
            jwks_refresh_cooldown_seconds
        )

        self.max_token_length = max_token_length

        self._signing_keys: dict[str, Any] = {}

        self._jwks_expires_at = 0.0

        self._last_jwks_refresh_attempt = float("-inf")

        self._lock = RLock()

        self._closed = False

        # Diagnostic counters

        self._validation_attempts = 0

        self._successful_validations = 0

        self._failed_validations = 0

        self._authorization_failures = 0

        self._jwks_requests = 0

        self._jwks_failures = 0

        self._jwks_cache_hits = 0

        self._jwks_cache_misses = 0

        self._http_client = (

            http_client_factory.create_httpx_client(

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

            raise JwtValidationError(
                "JWT validator is closed"
            )

    # =====================================================
    # Audited JWKS Retrieval
    # =====================================================

    def _refresh_jwks(self) -> None:

        self._ensure_open()

        self._jwks_requests += 1

        self._last_jwks_refresh_attempt = (
            time.monotonic()
        )

        try:

            response = self._http_client.get(

                self.jwks_uri,

                headers=get_context_headers(),
            )

            if response.status_code != 200:

                raise JwksRetrievalError(
                    "Trusted JWKS endpoint returned "
                    f"HTTP {response.status_code}"
                )

            jwks = response.json()

            if not isinstance(jwks, dict):

                raise JwksRetrievalError(
                    "Invalid JWKS document"
                )

            keys = jwks.get("keys")

            if not isinstance(keys, list):

                raise JwksRetrievalError(
                    "JWKS document does not contain keys"
                )

            signing_keys = {}

            for key_data in keys:

                if not isinstance(key_data, dict):

                    continue

                kid = key_data.get("kid")

                if not isinstance(kid, str) or not kid:

                    continue

                if key_data.get("kty") != "RSA":

                    continue

                if key_data.get("use") not in (
                    None,
                    "sig",
                ):

                    continue

                if key_data.get("alg") not in (
                    None,
                    "RS256",
                ):

                    continue

                key_operations = key_data.get(
                    "key_ops"
                )

                if key_operations is not None:

                    if (
                        not isinstance(
                            key_operations,
                            list,
                        )
                        or "verify" not in key_operations
                    ):

                        continue

                if kid in signing_keys:

                    raise JwksRetrievalError(
                        "Duplicate signing key identifier"
                    )

                public_key = jwt.PyJWK.from_dict(
                    key_data,
                    algorithm="RS256",
                ).key

                if getattr(
                    public_key,
                    "key_size",
                    0,
                ) < 2048:

                    continue

                signing_keys[kid] = public_key

            if not signing_keys:

                raise JwksRetrievalError(
                    "No supported RSA signing keys found"
                )

            self._signing_keys = signing_keys

            self._jwks_expires_at = (

                time.monotonic()

                + self.jwks_cache_ttl_seconds
            )

        except JwksRetrievalError:

            self._jwks_failures += 1

            raise

        except Exception as error:

            self._jwks_failures += 1

            raise JwksRetrievalError(

                "Unable to retrieve trusted signing keys: "

                f"{type(error).__name__}"

            ) from None

    # =====================================================
    # JWKS Cache and Key Rotation
    # =====================================================

    def _get_signing_key(
        self,
        kid: str,
    ):

        with self._lock:

            self._ensure_open()

            now = time.monotonic()

            cache_valid = (

                bool(self._signing_keys)

                and now < self._jwks_expires_at
            )

            if cache_valid and kid in self._signing_keys:

                self._jwks_cache_hits += 1

                return self._signing_keys[kid]

            self._jwks_cache_misses += 1

            time_since_refresh = (

                now

                - self._last_jwks_refresh_attempt
            )

            if (
                time_since_refresh
                >= self.jwks_refresh_cooldown_seconds
            ):

                self._refresh_jwks()

            elif not cache_valid:

                raise JwksRetrievalError(
                    "Signing keys unavailable during "
                    "JWKS refresh cooldown"
                )

            signing_key = self._signing_keys.get(
                kid
            )

            if signing_key is None:

                raise JwtValidationError(
                    "Unknown JWT signing key"
                )

            return signing_key

    def clear_jwks_cache(self) -> None:

        with self._lock:

            self._signing_keys.clear()

            self._jwks_expires_at = 0.0

            self._last_jwks_refresh_attempt = (
                float("-inf")
            )

    # =====================================================
    # Bearer Authorization Header Processing
    # =====================================================

    @staticmethod
    def extract_bearer_token(
        authorization_header: str | None,
    ) -> str:

        if not authorization_header:

            raise JwtValidationError(
                "Bearer authorization is required"
            )

        parts = authorization_header.split()

        if (
            len(parts) != 2

            or parts[0].lower() != "bearer"

            or not parts[1]
        ):

            raise JwtValidationError(
                "Invalid Bearer authorization header"
            )

        return parts[1]

    # =====================================================
    # Claim Extraction Helpers
    # =====================================================

    @staticmethod
    def _optional_string(
        source: dict,
        name: str,
    ) -> str | None:

        value = source.get(name)

        if isinstance(value, str) and value:

            return value

        return None

    @staticmethod
    def _extract_roles(
        source: Any,
    ) -> frozenset[str]:

        if not isinstance(source, dict):

            return frozenset()

        roles = source.get("roles")

        if not isinstance(roles, list):

            return frozenset()

        return frozenset(

            role

            for role in roles

            if isinstance(role, str) and role
        )

    # =====================================================
    # Authenticated Principal Construction
    # =====================================================

    def _create_principal(
        self,
        claims: dict[str, Any],
    ) -> AuthenticatedPrincipal:

        audience = claims["aud"]

        if isinstance(audience, str):

            audiences = (audience,)

        else:

            audiences = tuple(audience)

        authorized_party = self._optional_string(
            claims,
            "azp",
        )

        realm_roles = self._extract_roles(
            claims.get("realm_access")
        )

        client_roles = {}

        resource_access = claims.get(
            "resource_access"
        )

        if isinstance(resource_access, dict):

            for client_id, access in resource_access.items():

                if isinstance(client_id, str):

                    client_roles[client_id] = (
                        self._extract_roles(access)
                    )

        scope = claims.get("scope")

        scopes = (

            frozenset(scope.split())

            if isinstance(scope, str)

            else frozenset()
        )

        actor_type = (

            ActorType.AI_EMPLOYEE

            if authorized_party in self.ai_employee_clients

            else ActorType.HUMAN
        )

        not_before = claims.get("nbf")

        return AuthenticatedPrincipal(

            subject=claims["sub"],

            issuer=claims["iss"],

            audiences=audiences,

            authorized_party=authorized_party,

            preferred_username=self._optional_string(
                claims,
                "preferred_username",
            ),

            display_name=self._optional_string(
                claims,
                "name",
            ),

            token_id=self._optional_string(
                claims,
                "jti",
            ),

            token_type=self._optional_string(
                claims,
                "typ",
            ),

            issued_at=datetime.fromtimestamp(
                claims["iat"],
                tz=timezone.utc,
            ),

            expires_at=datetime.fromtimestamp(
                claims["exp"],
                tz=timezone.utc,
            ),

            not_before=(

                datetime.fromtimestamp(
                    not_before,
                    tz=timezone.utc,
                )

                if not_before is not None

                else None
            ),

            realm_roles=realm_roles,

            client_roles=client_roles,

            scopes=scopes,

            actor_type=actor_type,
        )

    # =====================================================
    # Cryptographic JWT Authentication
    # =====================================================

    def validate_token(
        self,
        access_token: str | SecretStr,
    ) -> AuthenticatedPrincipal:

        with self._lock:

            self._ensure_open()

            self._validation_attempts += 1

        if isinstance(access_token, SecretStr):

            access_token = (
                access_token.get_secret_value()
            )

        try:

            if (
                not isinstance(access_token, str)

                or not access_token

                or len(access_token) > self.max_token_length
            ):

                raise JwtValidationError(
                    "Invalid access token"
                )

            if access_token.count(".") != 2:

                raise JwtValidationError(
                    "Invalid JWT structure"
                )

            header = jwt.get_unverified_header(
                access_token
            )

            algorithm = header.get("alg")

            if algorithm not in self.allowed_algorithms:

                raise JwtValidationError(
                    "Unsupported JWT signing algorithm"
                )

            if "crit" in header:

                raise JwtValidationError(
                    "Unsupported critical JWT headers"
                )

            kid = header.get("kid")

            if (
                not isinstance(kid, str)

                or not kid

                or len(kid) > 256
            ):

                raise JwtValidationError(
                    "JWT signing key identifier required"
                )

            signing_key = self._get_signing_key(
                kid
            )

            claims = jwt.decode(

                access_token,

                key=signing_key,

                algorithms=list(
                    self.allowed_algorithms
                ),

                audience=self.expected_audience,

                issuer=self.issuer_uri,

                leeway=self.clock_skew_seconds,

                options={

                    "verify_signature": True,

                    "verify_exp": True,

                    "verify_nbf": True,

                    "verify_iat": True,

                    "verify_aud": True,

                    "verify_iss": True,

                    "require": [

                        "exp",

                        "iat",

                        "iss",

                        "sub",

                        "aud",

                        "typ",

                        "azp",
                    ],
                },
            )

            # ---------------------------------------------
            # Access token type enforcement
            # ---------------------------------------------

            if claims.get("typ") != "Bearer":

                raise JwtValidationError(
                    "Expected Keycloak Bearer access token"
                )

            # ---------------------------------------------
            # Mandatory claim type enforcement
            # ---------------------------------------------

            if (
                not isinstance(
                    claims.get("sub"),
                    str,
                )

                or not claims["sub"].strip()
            ):

                raise JwtValidationError(
                    "Invalid JWT subject"
                )

            for claim_name in (
                "iat",
                "exp",
                "nbf",
            ):

                if claim_name in claims:

                    if type(claims[claim_name]) is not int:

                        raise JwtValidationError(
                            "Invalid JWT temporal claim"
                        )

            if claims["exp"] <= claims["iat"]:

                raise JwtValidationError(
                    "Invalid JWT validity interval"
                )

            # ---------------------------------------------
            # Authorized party enforcement
            # ---------------------------------------------

            authorized_party = claims.get("azp")

            if (
                not isinstance(
                    authorized_party,
                    str,
                )

                or not authorized_party
            ):

                raise JwtValidationError(
                    "Invalid authorized party"
                )

            if self.allowed_authorized_parties is not None:

                if (
                    authorized_party
                    not in self.allowed_authorized_parties
                ):

                    raise JwtValidationError(
                        "JWT authorized party not trusted"
                    )

            principal = self._create_principal(
                claims
            )

        except jwt.ExpiredSignatureError:

            self._record_validation_failure()

            raise JwtValidationError(
                "Access token expired"
            ) from None

        except jwt.InvalidAudienceError:

            self._record_validation_failure()

            raise JwtValidationError(
                "Access token audience mismatch"
            ) from None

        except jwt.InvalidIssuerError:

            self._record_validation_failure()

            raise JwtValidationError(
                "Access token issuer mismatch"
            ) from None

        except jwt.ImmatureSignatureError:

            self._record_validation_failure()

            raise JwtValidationError(
                "Access token is not yet valid"
            ) from None

        except jwt.InvalidSignatureError:

            self._record_validation_failure()

            raise JwtValidationError(
                "Invalid access token signature"
            ) from None

        except jwt.MissingRequiredClaimError:

            self._record_validation_failure()

            raise JwtValidationError(
                "Required JWT claim missing"
            ) from None

        except (
            JwtValidationError,
            JwksRetrievalError,
        ):

            self._record_validation_failure()

            raise

        except (
            jwt.InvalidTokenError,
            ValueError,
            TypeError,
            OverflowError,
            OSError,
        ):

            self._record_validation_failure()

            raise JwtValidationError(
                "Invalid access token"
            ) from None

        with self._lock:

            self._successful_validations += 1

        return principal

    def _record_validation_failure(self) -> None:

        with self._lock:

            self._failed_validations += 1

    # =====================================================
    # Authentication and Authorization
    # =====================================================

    def authenticate(
        self,
        authorization_header: str | None,
        *,
        required_roles: Iterable[str] | None = None,
        required_scopes: Iterable[str] | None = None,
    ) -> AuthenticatedPrincipal:

        access_token = self.extract_bearer_token(
            authorization_header
        )

        principal = self.validate_token(
            access_token
        )

        try:

            if required_roles is not None:

                principal.require_all_roles(
                    required_roles
                )

            if required_scopes is not None:

                for scope in required_scopes:

                    principal.require_scope(scope)

        except JwtAuthorizationError:

            with self._lock:

                self._authorization_failures += 1

            raise

        return principal

    # =====================================================
    # Authenticated Execution Context
    # =====================================================

    def create_authenticated_context(
        self,
        principal: AuthenticatedPrincipal,
        *,
        application_name: str,
        correlation_id: str | None = None,
        conversation_id: str | None = None,
    ):
        """
        Construct execution identity using validated JWT
        claims rather than caller-supplied actor headers.
        """

        return create_execution_context(

            actor_subject=principal.subject,

            actor_name=principal.actor_name,

            actor_type=principal.actor_type,

            application_name=application_name,

            correlation_id=correlation_id,

            conversation_id=conversation_id,
        )

    # =====================================================
    # Safe Diagnostic Statistics
    # =====================================================

    def get_statistics(self) -> dict[str, Any]:

        with self._lock:

            return {

                "issuer": self.issuer_uri,

                "expected_audience":
                    self.expected_audience,

                "jwks_uri": self.jwks_uri,

                "allowed_algorithms":
                    list(self.allowed_algorithms),

                "validation_attempts":
                    self._validation_attempts,

                "successful_validations":
                    self._successful_validations,

                "failed_validations":
                    self._failed_validations,

                "authorization_failures":
                    self._authorization_failures,

                "jwks_requests":
                    self._jwks_requests,

                "jwks_failures":
                    self._jwks_failures,

                "jwks_cache_hits":
                    self._jwks_cache_hits,

                "jwks_cache_misses":
                    self._jwks_cache_misses,

                "cached_signing_keys":
                    len(self._signing_keys),

                "jwks_cache_valid": (

                    bool(self._signing_keys)

                    and time.monotonic()
                    < self._jwks_expires_at
                ),

                "closed": self._closed,
            }

    # =====================================================
    # Resource Cleanup
    # =====================================================

    def close(self) -> None:

        with self._lock:

            if self._closed:

                return

            self._closed = True

            self._signing_keys.clear()

            self._http_client.close()