from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

REDACTED = "[REDACTED]"
_REDACTED_PATH = "[HOST_PATH]"

_SENSITIVE_KEY_TOKENS = (
    "PASSWORD",
    "PASSWD",
    "PWD",
    "SECRET",
    "TOKEN",
    "API_KEY",
    "APIKEY",
    "PRIVATE_KEY",
    "AUTH",
    "CREDENTIAL",
    "BEARER",
    "JWT",
    "COOKIE",
    "SESSION",
    "DSN",
    "DATABASE_URL",
    "CONNECTION_STRING",
    "ACCESS_KEY",
    "CLIENT_SECRET",
    "SIGNING_KEY",
    "ENCRYPTION_KEY",
)

_SENSITIVE_KEY_RE = re.compile(
    "|".join(re.escape(token) for token in _SENSITIVE_KEY_TOKENS),
    re.IGNORECASE,
)

# PEM private key blocks
_PEM_BLOCK_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.IGNORECASE,
)

# URL embedded credentials: scheme://user:pass@host
_URL_CREDS_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^/\s:@]+:)([^/\s@]+)(@)")

# Authorization headers (Bearer / Basic)
_AUTH_HEADER_RE = re.compile(r"(?i)(Authorization\s*:\s*(?:Bearer|Basic)\s+)([A-Za-z0-9._~+/=-]+)")
_BEARER_TOKEN_RE = re.compile(r"(?i)\b(Bearer\s+)([A-Za-z0-9._~+/=-]{8,})")

# Known provider token prefixes
_PROVIDER_TOKEN_RE = re.compile(
    r"\b(?:ghp_[A-Za-z0-9]{16,}|gho_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,}|"
    r"sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{20,}|"
    r"xox[bp]-[A-Za-z0-9-]{10,}|glpat-[A-Za-z0-9_-]{12,})\b"
)

# JWT tokens (header.payload.signature)
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{4,}\b")

# JSON secret fields: "api_key": "value"
_JSON_SECRET_RE = re.compile(
    r'(?i)("(?:'
    + "|".join(re.escape(token) for token in _SENSITIVE_KEY_TOKENS)
    + r'|[^"]*(?:password|secret|token|api_key|apikey|private_key|credential)[^"]*)"\s*:\s*")'
    r'([^"]+)(")'
)

# Inline key=value secrets
_INLINE_KV_RE = re.compile(
    r"(?i)\b([A-Za-z0-9_.-]*(?:password|passwd|secret|token|api_key|apikey|private_key|"
    r"access_key|client_secret|credential|auth_token|database_url|connection_string)"
    r"[A-Za-z0-9_.-]*\s*=\s*)([^\s\"',;]+)"
)

# Host filesystem paths to scrub from error messages and sanitized metadata
_HOST_PATH_RE = re.compile(
    r"(?:(?<=[\s'\"(\[:=])|^)(?:/home/[^\s'\"\)\],;:]+|/root(?:/[^\s'\"\)\],;:]+)?|"
    r"/run/user/[^\s'\"\)\],;:]+|/var/[^\s'\"\)\],;:]+|/tmp/[^\s'\"\)\],;:]+)"
)


class SecretRedactor:
    """Pure-domain secret redactor and host filesystem path sanitizer."""

    def is_sensitive_key(self, key: str) -> bool:
        return bool(_SENSITIVE_KEY_RE.search(key))

    def redact_text(self, text: str) -> str:
        if not text:
            return text
        result = _PEM_BLOCK_RE.sub(REDACTED, text)
        result = _URL_CREDS_RE.sub(rf"\1{REDACTED}\3", result)
        result = _AUTH_HEADER_RE.sub(rf"\1{REDACTED}", result)
        result = _BEARER_TOKEN_RE.sub(rf"\1{REDACTED}", result)
        result = _PROVIDER_TOKEN_RE.sub(REDACTED, result)
        result = _JWT_RE.sub(REDACTED, result)
        result = _JSON_SECRET_RE.sub(rf"\1{REDACTED}\3", result)
        result = _INLINE_KV_RE.sub(rf"\1{REDACTED}", result)
        return result

    def redact_mapping(
        self, mapping: Mapping[str, str], *, sanitize_paths: bool = False
    ) -> dict[str, str]:
        redacted: dict[str, str] = {}
        for key, value in mapping.items():
            if self.is_sensitive_key(key):
                redacted[key] = REDACTED
            else:
                cleaned = self.redact_text(value)
                if sanitize_paths:
                    cleaned = self.sanitize_host_paths(cleaned)
                redacted[key] = cleaned
        return redacted

    def redact_command(self, args: Sequence[str]) -> tuple[str, ...]:
        return tuple(self.redact_text(arg) for arg in args)

    def sanitize_host_paths(self, text: str) -> str:
        if not text:
            return text
        return _HOST_PATH_RE.sub(_REDACTED_PATH, text)

    def sanitize_error_text(self, text: str) -> str:
        return self.sanitize_host_paths(self.redact_text(text))
