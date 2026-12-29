from __future__ import annotations

import re

from podman_mcp.domain.exceptions import RemoteHostUnsupportedError, ValidationError

_REMOTE_SCHEME_RE = re.compile(
    r"(?i)(?:^|[\s/])(?:ssh|podman\+ssh|tcp|http|https|unix)://",
)
_REMOTE_USER_HOST_RE = re.compile(r"^(?!.*@sha(?:256|384|512):)[A-Za-z0-9._-]+@[A-Za-z0-9._-]+:")
_WHITESPACE_RE = re.compile(r"\s")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_SHELL_META_CHARS = frozenset(";|&$`(){}[]<>\\'\"!~")


def reject_remote_uri(value: str, *, field_name: str) -> None:
    """Reject remote host URIs or user@host: syntax with RemoteHostUnsupportedError."""
    if _REMOTE_SCHEME_RE.search(value) or _REMOTE_USER_HOST_RE.match(value):
        raise RemoteHostUnsupportedError(
            f"Invalid {field_name}: remote host URIs are not supported; only local rootless "
            "Podman operations are allowed."
        )


def validate_identifier_guards(
    value: str,
    *,
    field_name: str,
    allow_root_slash: bool = False,
) -> str:
    """Enforce ordered global pre-validation guards on identifiers, paths, and keys."""
    # 1. Remote host URI rejection
    reject_remote_uri(value, field_name=field_name)

    # 2. Empty / whitespace rejection
    if not value or _WHITESPACE_RE.search(value):
        raise ValidationError(
            f"Invalid {field_name}: value must be non-empty and contain no whitespace."
        )

    # 3. Wildcard rejection
    if "*" in value or "?" in value:
        raise ValidationError(
            f"Invalid {field_name}: wildcards are prohibited; provide an exact resource identifier."
        )

    # 4. Control character & NUL rejection
    if _CONTROL_CHAR_RE.search(value):
        raise ValidationError(
            f"Invalid {field_name}: control characters and NUL bytes are prohibited."
        )

    # 5. Path traversal & standalone dot rejection
    if value in {".", ".."} or ".." in value:
        raise ValidationError(
            f"Invalid {field_name}: standalone dot and path traversal ('..') sequences are "
            "prohibited."
        )

    # 6. Shell metacharacter rejection
    if any(ch in _SHELL_META_CHARS for ch in value):
        raise ValidationError(
            f"Invalid {field_name}: shell metacharacters are prohibited; provide an exact "
            "valid identifier."
        )

    if value == "/" and not allow_root_slash:
        raise ValidationError(f"Invalid {field_name}: '/' is not a valid resource identifier.")

    return value
