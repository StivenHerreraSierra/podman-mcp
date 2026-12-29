from __future__ import annotations

import os
import posixpath
import re
from collections.abc import Mapping
from dataclasses import dataclass

from podman_mcp.domain.exceptions import (
    RemoteHostUnsupportedError,
    RootlessRequiredError,
    ValidationError,
)

_ROOTFUL_SOCKET_PATHS = frozenset(
    {
        "/run/podman/podman.sock",
        "/var/run/podman/podman.sock",
        "/var/run/docker.sock",
        "/run/docker.sock",
    }
)
_SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*)://(.*)$")
_USER_HOST_RE = re.compile(r"^[A-Za-z0-9._-]+@[A-Za-z0-9._-]+:")
_API_VERSION_RE = re.compile(r"^v[0-9]+\.[0-9]+(?:\.[0-9]+)?$")
_ALLOWED_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


@dataclass(frozen=True, slots=True)
class AppConfig:
    socket_path: str
    api_version: str = "v5.0.0"
    default_timeout_seconds: float = 15.0
    exec_timeout_seconds: float = 30.0
    max_exec_timeout_seconds: float = 120.0
    pull_timeout_seconds: float = 300.0
    build_timeout_seconds: float = 300.0
    default_page_limit: int = 20
    max_page_limit: int = 100
    default_log_lines: int = 100
    max_log_lines: int = 1000
    max_log_bytes: int = 65_536
    max_exec_output_bytes: int = 65_536
    max_dockerfile_bytes: int = 262_144
    log_level: str = "INFO"


def _resolve_socket_path(env: Mapping[str, str], *, euid: int) -> str:
    raw_socket = env.get("PODMAN_SOCKET_PATH", "").strip()
    source_name = "PODMAN_SOCKET_PATH"

    if not raw_socket:
        container_host = env.get("CONTAINER_HOST", "").strip()
        if container_host:
            raw_socket = container_host
            source_name = "CONTAINER_HOST"

    if not raw_socket:
        xdg_runtime_dir = env.get("XDG_RUNTIME_DIR", "").strip()
        if xdg_runtime_dir:
            raw_socket = f"{xdg_runtime_dir.rstrip('/')}/podman/podman.sock"
        else:
            raw_socket = f"/run/user/{euid}/podman/podman.sock"
        source_name = "default rootless socket"

    if _USER_HOST_RE.match(raw_socket):
        raise RemoteHostUnsupportedError(
            f"Invalid {source_name}: remote host connections are not supported."
        )

    scheme_match = _SCHEME_RE.match(raw_socket)
    if scheme_match:
        scheme = scheme_match.group(1).lower()
        rest = scheme_match.group(2)
        if scheme != "unix":
            raise RemoteHostUnsupportedError(
                f"Invalid {source_name}: scheme '{scheme}://' is not supported; only local "
                "rootless Unix domain sockets are allowed."
            )
        socket_path = rest
    else:
        socket_path = raw_socket

    if not socket_path or not socket_path.startswith("/"):
        raise ValidationError(
            f"Invalid {source_name}: local Podman socket path must be an absolute Unix socket path."
        )
    if "\x00" in socket_path or ".." in socket_path.split("/"):
        raise ValidationError(
            f"Invalid {source_name}: socket path contains disallowed traversal or control characters."
        )

    normalized = posixpath.normpath(socket_path)
    if normalized in _ROOTFUL_SOCKET_PATHS:
        raise RootlessRequiredError(
            f"Invalid {source_name}: rootful socket '{normalized}' is prohibited; use a local "
            "rootless user Podman socket."
        )

    return normalized


def _parse_float(
    env: Mapping[str, str],
    key: str,
    default: float,
    *,
    min_value: float,
    max_value: float,
) -> float:
    raw = env.get(key)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise ValidationError(f"Invalid {key}: expected a positive number.") from exc
    if value < min_value or value > max_value:
        raise ValidationError(
            f"Invalid {key}: value {value} must be between {min_value} and {max_value}."
        )
    return value


def _parse_int(
    env: Mapping[str, str],
    key: str,
    default: int,
    *,
    min_value: int,
    max_value: int,
) -> int:
    raw = env.get(key)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValidationError(f"Invalid {key}: expected an integer.") from exc
    if value < min_value or value > max_value:
        raise ValidationError(
            f"Invalid {key}: value {value} must be between {min_value} and {max_value}."
        )
    return value


def load_config(
    env: Mapping[str, str] | None = None,
    *,
    euid: int | None = None,
) -> AppConfig:
    """Load and validate externalized server configuration from environment variables."""
    resolved_env: Mapping[str, str] = os.environ if env is None else env
    resolved_euid = os.geteuid() if euid is None else euid

    if resolved_euid == 0:
        raise RootlessRequiredError(
            "Running Podman MCP Server as root (UID 0) is prohibited; run as a non-root user."
        )

    socket_path = _resolve_socket_path(resolved_env, euid=resolved_euid)

    api_version = resolved_env.get("PODMAN_API_VERSION", "v5.0.0").strip() or "v5.0.0"
    if not _API_VERSION_RE.fullmatch(api_version):
        raise ValidationError(
            f"Invalid PODMAN_API_VERSION '{api_version}': expected format like 'v5.0.0'."
        )

    default_timeout = _parse_float(
        resolved_env, "PODMAN_DEFAULT_TIMEOUT_SECONDS", 15.0, min_value=0.1, max_value=300.0
    )
    exec_timeout = _parse_float(
        resolved_env, "PODMAN_EXEC_TIMEOUT_SECONDS", 30.0, min_value=0.1, max_value=600.0
    )
    max_exec_timeout = _parse_float(
        resolved_env, "PODMAN_MAX_EXEC_TIMEOUT_SECONDS", 120.0, min_value=0.1, max_value=3600.0
    )
    if max_exec_timeout < exec_timeout:
        raise ValidationError(
            "Invalid timeout bounds: PODMAN_MAX_EXEC_TIMEOUT_SECONDS must be greater than or "
            "equal to PODMAN_EXEC_TIMEOUT_SECONDS."
        )

    pull_timeout = _parse_float(
        resolved_env, "PODMAN_PULL_TIMEOUT_SECONDS", 300.0, min_value=1.0, max_value=3600.0
    )
    build_timeout = _parse_float(
        resolved_env, "PODMAN_BUILD_TIMEOUT_SECONDS", 300.0, min_value=1.0, max_value=3600.0
    )

    default_page_limit = _parse_int(
        resolved_env, "PODMAN_DEFAULT_PAGE_LIMIT", 20, min_value=1, max_value=1000
    )
    max_page_limit = _parse_int(
        resolved_env, "PODMAN_MAX_PAGE_LIMIT", 100, min_value=1, max_value=1000
    )
    if max_page_limit < default_page_limit:
        raise ValidationError(
            "Invalid pagination bounds: PODMAN_MAX_PAGE_LIMIT must be greater than or equal to "
            "PODMAN_DEFAULT_PAGE_LIMIT."
        )

    default_log_lines = _parse_int(
        resolved_env, "PODMAN_DEFAULT_LOG_LINES", 100, min_value=1, max_value=10_000
    )
    max_log_lines = _parse_int(
        resolved_env, "PODMAN_MAX_LOG_LINES", 1000, min_value=1, max_value=10_000
    )
    if max_log_lines < default_log_lines:
        raise ValidationError(
            "Invalid log bounds: PODMAN_MAX_LOG_LINES must be greater than or equal to "
            "PODMAN_DEFAULT_LOG_LINES."
        )

    max_log_bytes = _parse_int(
        resolved_env, "PODMAN_MAX_LOG_BYTES", 65_536, min_value=1024, max_value=1_048_576
    )
    max_exec_output_bytes = _parse_int(
        resolved_env, "PODMAN_MAX_EXEC_OUTPUT_BYTES", 65_536, min_value=1024, max_value=1_048_576
    )
    max_dockerfile_bytes = _parse_int(
        resolved_env, "PODMAN_MAX_DOCKERFILE_BYTES", 262_144, min_value=1024, max_value=1_048_576
    )

    log_level = resolved_env.get("PODMAN_MCP_LOG_LEVEL", "INFO").strip().upper() or "INFO"
    if log_level not in _ALLOWED_LOG_LEVELS:
        raise ValidationError(
            f"Invalid PODMAN_MCP_LOG_LEVEL '{log_level}': allowed levels are "
            f"{', '.join(sorted(_ALLOWED_LOG_LEVELS))}."
        )

    return AppConfig(
        socket_path=socket_path,
        api_version=api_version,
        default_timeout_seconds=default_timeout,
        exec_timeout_seconds=exec_timeout,
        max_exec_timeout_seconds=max_exec_timeout,
        pull_timeout_seconds=pull_timeout,
        build_timeout_seconds=build_timeout,
        default_page_limit=default_page_limit,
        max_page_limit=max_page_limit,
        default_log_lines=default_log_lines,
        max_log_lines=max_log_lines,
        max_log_bytes=max_log_bytes,
        max_exec_output_bytes=max_exec_output_bytes,
        max_dockerfile_bytes=max_dockerfile_bytes,
        log_level=log_level,
    )
