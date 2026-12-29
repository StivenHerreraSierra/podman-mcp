from __future__ import annotations

import asyncio
import json

import httpx

from podman_mcp.domain.exceptions import (
    DomainError,
    InvalidResourceStateError,
    OperationCancelledError,
    OperationTimeoutError,
    PodmanRuntimeError,
    PodmanUnavailableError,
    ResourceConflictError,
    ResourceInUseError,
    ResourceNotFoundError,
    ValidationError,
)
from podman_mcp.domain.services.redactor import SecretRedactor

_REDACTOR = SecretRedactor()


def extract_podman_error_detail(body: bytes | str) -> str:
    """Extract and sanitize human-readable error detail from a Libpod JSON or text body."""
    raw = body.decode("utf-8", errors="replace") if isinstance(body, bytes) else body
    raw = raw.strip()
    if not raw:
        return "Podman returned an empty error response."
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            cause = str(parsed.get("cause") or "").strip()
            message = str(parsed.get("message") or "").strip()
            detail = cause or message or raw
        else:
            detail = raw
    except json.JSONDecodeError:
        detail = raw
    return _REDACTOR.sanitize_error_text(detail)


def translate_podman_http_error(
    status_code: int,
    body: bytes | str,
    *,
    resource: str = "resource",
    action: str = "operation",
) -> DomainError:
    """Map Podman Libpod v5 HTTP error responses into sanitized domain exceptions."""
    detail = extract_podman_error_detail(body)
    lower = detail.lower()

    if status_code == 304:
        return InvalidResourceStateError(
            f"Cannot perform {action}: {resource} is already in the requested state."
        )
    if status_code == 400:
        return ValidationError(f"Podman rejected the request: {detail}")
    if status_code == 404:
        return ResourceNotFoundError(f"Local {resource} not found: {detail}")
    if status_code == 409:
        if (
            any(
                marker in lower
                for marker in (
                    "in use",
                    "being used",
                    "dependent",
                    "has active",
                    "container",
                    "attached",
                    "referenced",
                )
            )
            and "already exists" not in lower
        ):
            if "running" in lower or "is active" in lower or "cannot remove" in lower:
                if "volume" in lower or "image" in lower or "network" in lower:
                    return ResourceInUseError(
                        f"Cannot remove {resource}: it is currently in use ({detail})."
                    )
                return InvalidResourceStateError(
                    f"Cannot perform {action} on {resource} in its current state ({detail})."
                )
            return ResourceInUseError(
                f"Cannot remove {resource}: it is currently in use ({detail})."
            )
        return ResourceConflictError(f"Resource conflict for {resource}: {detail}")

    return PodmanRuntimeError(f"Podman API error ({status_code}) during {action}: {detail}")


def translate_transport_error(exc: Exception) -> DomainError:
    """Translate httpx/asyncio transport exceptions into domain exceptions."""
    if isinstance(exc, DomainError):
        return exc
    if isinstance(exc, asyncio.CancelledError):
        return OperationCancelledError("The Podman operation was cancelled by the client.")
    if isinstance(exc, (httpx.TimeoutException, TimeoutError)):
        return OperationTimeoutError("The Podman operation exceeded its configured timeout.")
    if isinstance(
        exc,
        (
            httpx.ConnectError,
            httpx.ConnectTimeout,
            httpx.NetworkError,
            FileNotFoundError,
            ConnectionError,
            PermissionError,
        ),
    ):
        return PodmanUnavailableError(
            "Local rootless Podman service is not running or unreachable."
        )
    return PodmanRuntimeError("Unexpected communication error with local rootless Podman.")
