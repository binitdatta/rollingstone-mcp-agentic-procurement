import json
import re

from collections.abc import Mapping
from typing import Any
from urllib.parse import (
    parse_qsl,
    urlencode,
    urlsplit,
    urlunsplit,
)

from rollingstone_common.configuration import get_settings


REDACTED = "[REDACTED]"
OMITTED = "[PAYLOAD OMITTED]"
TRUNCATED = "[PAYLOAD LIMIT EXCEEDED]"


class PayloadRedactor:
    """
    Centralized sensitive-data redaction for HTTP, OAuth2,
    MCP JSON-RPC and Anthropic Claude audit records.

    Redaction creates sanitized copies and never modifies
    the original request or response.
    """

    def __init__(self) -> None:

        settings = get_settings()

        self.max_payload_bytes = settings.audit_max_payload_bytes

        self.sensitive_headers = {
            name.lower()
            for name in settings.audit_sensitive_headers
        }

        self.sensitive_headers.update({
            "x-auth-token",
            "x-access-token",
            "x-client-secret",
            "x-csrf-token",
            "x-session-token",
        })

        self.sensitive_fields = {
            self._normalize_key(name)
            for name in settings.audit_sensitive_fields
        }

        self.sensitive_fields.update({
            "authorization",
            "proxy_authorization",
            "client_assertion",
            "client_password",
            "database_password",
            "db_password",
            "anthropic_api_key",
            "openai_api_key",
            "session_token",
            "session_cookie",
            "credentials",
            "credential",
            "token",
            "cookie",
            "set_cookie",
            "code_verifier",
            "api_key",
            "x_api_key",
            "x_auth_token",
        })

        self.secret_patterns = [

            # OAuth2 Bearer credentials
            re.compile(
                r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+"
            ),

            # HTTP Basic credentials
            re.compile(
                r"(?i)\bBasic\s+[A-Za-z0-9+/=]+"
            ),

            # JWT compact serialization
            re.compile(
                r"\beyJ[A-Za-z0-9_-]+\."
                r"[A-Za-z0-9_-]+\."
                r"[A-Za-z0-9_-]+\b"
            ),

            # Anthropic and OpenAI-style API keys
            re.compile(
                r"\bsk-[A-Za-z0-9_-]{10,}\b"
            ),

            # PEM private keys
            re.compile(
                r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
                r".*?"
                r"-----END [A-Z0-9 ]*PRIVATE KEY-----",
                re.DOTALL,
            ),

            # Common credential assignments in free text
            re.compile(
                r"""(?i)\b(?:password|client_secret|"""
                r"""clientSecret|api_key|apiKey|"""
                r"""access_token|refresh_token|"""
                r"""subject_token|private_key)"""
                r"""\s*[:=]\s*"""
                r"""(?:"[^"]*"|'[^']*'|[^\s&,;]+)"""
            ),
        ]

    # ---------------------------------------------------------
    # Field Name Normalization
    # ---------------------------------------------------------

    @staticmethod
    def _normalize_key(key: str) -> str:
        """
        Normalize camelCase, PascalCase, kebab-case
        and snake_case credential names.
        """

        normalized = re.sub(
            r"([a-z0-9])([A-Z])",
            r"\1_\2",
            str(key),
        )

        return normalized.lower().replace("-", "_").strip()

    def is_sensitive_field(self, key: str) -> bool:

        normalized = self._normalize_key(key)

        if normalized in self.sensitive_fields:
            return True

        sensitive_suffixes = (
            "_password",
            "_secret",
            "_api_key",
            "_access_token",
            "_refresh_token",
            "_private_key",
        )

        return normalized.endswith(sensitive_suffixes)

    # ---------------------------------------------------------
    # Free Text Sanitization
    # ---------------------------------------------------------

    def redact_text(self, value: str) -> str:

        sanitized = value

        for pattern in self.secret_patterns:
            sanitized = pattern.sub(REDACTED, sanitized)

        return sanitized

    # ---------------------------------------------------------
    # HTTP Header Sanitization
    # ---------------------------------------------------------

    def redact_headers(
        self,
        headers: Mapping[str, Any],
    ) -> dict[str, Any]:

        result = {}

        for key, value in headers.items():

            if (
                key.lower() in self.sensitive_headers
                or self.is_sensitive_field(key)
            ):
                result[key] = REDACTED

            elif isinstance(value, (list, tuple)):
                result[key] = [
                    self.redact_text(str(item))
                    for item in value
                ]

            else:
                result[key] = self.redact_text(str(value))

        return result

    # ---------------------------------------------------------
    # Recursive JSON Sanitization
    # ---------------------------------------------------------

    def redact_json(
        self,
        payload: Any,
        depth: int = 0,
    ) -> Any:

        if depth > 100:
            return OMITTED

        if isinstance(payload, Mapping):

            result = {}

            for key, value in payload.items():

                if self.is_sensitive_field(str(key)):
                    result[str(key)] = REDACTED

                else:
                    safe_key = self.redact_text(str(key))

                    result[safe_key] = self.redact_json(
                        value,
                        depth + 1,
                    )

            return result

        if isinstance(payload, (list, tuple)):

            return [
                self.redact_json(item, depth + 1)
                for item in payload
            ]

        if isinstance(payload, str):
            return self.redact_text(payload)

        if payload is None:
            return None

        if isinstance(payload, (int, float, bool)):
            return payload

        return OMITTED

    # ---------------------------------------------------------
    # OAuth2 Form Payload Sanitization
    # ---------------------------------------------------------

    def redact_form(
        self,
        payload: str,
    ) -> list[dict[str, str]]:

        fields = parse_qsl(
            payload,
            keep_blank_values=True,
            errors="strict",
            max_num_fields=10000,
        )

        return [
            {
                "name": self.redact_text(key),
                "value": (
                    REDACTED
                    if self.is_sensitive_field(key)
                    else self.redact_text(value)
                ),
            }
            for key, value in fields
        ]

    # ---------------------------------------------------------
    # URL Sanitization
    # ---------------------------------------------------------

    def redact_url(self, url: str) -> str:

        try:

            parsed = urlsplit(url)

            safe_parameters = []

            for key, value in parse_qsl(
                parsed.query,
                keep_blank_values=True,
                errors="strict",
                max_num_fields=10000,
            ):

                safe_value = (
                    REDACTED
                    if self.is_sensitive_field(key)
                    or key.lower() in {"code", "state"}
                    else self.redact_text(value)
                )

                safe_parameters.append(
                    (self.redact_text(key), safe_value)
                )

            safe_netloc = parsed.netloc

            if "@" in safe_netloc:
                safe_netloc = safe_netloc.rsplit("@", 1)[1]

            return urlunsplit((
                parsed.scheme,
                safe_netloc,
                self.redact_text(parsed.path),
                urlencode(safe_parameters),
                "",
            ))

        except (ValueError, UnicodeError):
            return "[INVALID URL OMITTED]"

    # ---------------------------------------------------------
    # Unified HTTP Payload Sanitization
    # ---------------------------------------------------------

    def redact_payload(
        self,
        payload: bytes | str | None,
        content_type: str = "application/json",
    ) -> Any:

        if payload is None or payload == b"" or payload == "":
            return None

        if isinstance(payload, bytes):

            payload_size = len(payload)

            if payload_size > self.max_payload_bytes:
                return self._oversized_payload(payload_size)

            try:
                text = payload.decode("utf-8")
            except UnicodeDecodeError:
                return self._omitted_payload(
                    "Non-UTF-8 payload",
                    payload_size,
                )

        else:

            payload_size = len(payload.encode("utf-8"))

            if payload_size > self.max_payload_bytes:
                return self._oversized_payload(payload_size)

            text = payload

        media_type = (
            content_type.split(";")[0].strip().lower()
        )

        try:

            if (
                media_type == "application/json"
                or media_type.endswith("+json")
            ):

                return self.redact_json(json.loads(text))

            if media_type == "application/x-www-form-urlencoded":

                return {
                    "content_type": media_type,
                    "form_fields": self.redact_form(text),
                }

            if media_type == "text/event-stream":

                return self._omitted_payload(
                    "Requires streaming event redaction",
                    payload_size,
                )

            return self._omitted_payload(
                f"Unsupported content type: {media_type}",
                payload_size,
            )

        except (
            ValueError,
            TypeError,
            UnicodeError,
            RecursionError,
        ):

            return self._omitted_payload(
                "Malformed or unsupported payload",
                payload_size,
            )

    # ---------------------------------------------------------
    # Safe Error Sanitization
    # ---------------------------------------------------------

    def redact_error(self, error: Exception | str) -> str:

        sanitized = self.redact_text(str(error))

        return sanitized[:4000]

    # ---------------------------------------------------------
    # Payload Metadata
    # ---------------------------------------------------------

    def _oversized_payload(
        self,
        payload_size: int,
    ) -> dict[str, Any]:

        return {
            "_audit_status": TRUNCATED,
            "_original_size_bytes": payload_size,
            "_max_payload_bytes": self.max_payload_bytes,
            "_payload_omitted": True,
        }

    @staticmethod
    def _omitted_payload(
        reason: str,
        payload_size: int,
    ) -> dict[str, Any]:

        return {
            "_audit_status": OMITTED,
            "_reason": reason,
            "_original_size_bytes": payload_size,
            "_payload_omitted": True,
        }


# -------------------------------------------------------------
# Shared Redactor Instance
# -------------------------------------------------------------

payload_redactor = PayloadRedactor()