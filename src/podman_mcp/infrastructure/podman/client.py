from __future__ import annotations

import asyncio
import os
import stat
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from podman_mcp.domain.exceptions import (
    DomainError,
    OperationCancelledError,
    PodmanUnavailableError,
    RootlessRequiredError,
)
from podman_mcp.infrastructure.podman.exceptions import (
    translate_podman_http_error,
    translate_transport_error,
)

TimeoutCategory = Literal["default", "exec", "pull", "build"]


@dataclass(frozen=True, slots=True)
class TimeoutConfig:
    default: float = 15.0
    exec: float = 30.0
    pull: float = 300.0
    build: float = 300.0

    def for_category(self, category: TimeoutCategory) -> float:
        if category == "exec":
            return self.exec
        if category == "pull":
            return self.pull
        if category == "build":
            return self.build
        return self.default


class PodmanSocketClient:
    """Asynchronous Libpod REST API v5 client over a local rootless Unix domain socket."""

    def __init__(
        self,
        socket_path: str,
        *,
        api_version: str = "v5.0.0",
        timeouts: TimeoutConfig | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        verify_socket_fs: bool = True,
        euid: int | None = None,
    ) -> None:
        self._socket_path = socket_path
        self._api_version = api_version
        self._timeouts = timeouts or TimeoutConfig()
        self._verify_socket_fs = verify_socket_fs
        self._euid = os.geteuid() if euid is None else euid
        self._rootless_verified = False

        resolved_transport = (
            transport if transport is not None else httpx.AsyncHTTPTransport(uds=socket_path)
        )
        self._client = httpx.AsyncClient(
            transport=resolved_transport,
            base_url="http://d",
            timeout=self._build_timeout(self._timeouts.default),
        )

    @property
    def socket_path(self) -> str:
        return self._socket_path

    @property
    def api_version(self) -> str:
        return self._api_version

    @property
    def timeouts(self) -> TimeoutConfig:
        return self._timeouts

    def build_path(self, suffix: str) -> str:
        cleaned = suffix if suffix.startswith("/") else f"/{suffix}"
        return f"/{self._api_version}/libpod{cleaned}"

    def _build_timeout(self, seconds: float) -> httpx.Timeout:
        return httpx.Timeout(connect=min(5.0, seconds), read=seconds, write=seconds, pool=5.0)

    def _resolve_timeout(
        self,
        category: TimeoutCategory,
        override: float | None = None,
    ) -> httpx.Timeout:
        seconds = override if override is not None else self._timeouts.for_category(category)
        return self._build_timeout(seconds)

    def _check_socket_filesystem(self) -> None:
        if not self._verify_socket_fs:
            return
        if self._euid == 0:
            raise RootlessRequiredError("Running as root (UID 0) is prohibited.")
        try:
            st = os.stat(self._socket_path)
        except OSError as exc:
            raise PodmanUnavailableError(
                "Local rootless Podman service is not running or unreachable."
            ) from exc
        if not stat.S_ISSOCK(st.st_mode):
            raise PodmanUnavailableError(
                "Configured Podman endpoint is not a valid local Unix domain socket."
            )
        if st.st_uid != self._euid:
            raise RootlessRequiredError(
                "Podman socket is not owned by the current non-root user; rootful sockets are "
                "prohibited."
            )

    async def verify_rootless(self) -> None:
        """Verify local socket ownership and assert host.security.rootless == True."""
        if self._rootless_verified:
            return
        self._check_socket_filesystem()
        try:
            response = await self._client.request(
                "GET",
                self.build_path("/info"),
                timeout=self._build_timeout(self._timeouts.default),
            )
        except asyncio.CancelledError as exc:
            raise OperationCancelledError(
                "The Podman operation was cancelled by the client."
            ) from exc
        except Exception as exc:
            self._rootless_verified = False
            raise translate_transport_error(exc) from exc

        if response.status_code >= 400:
            raise translate_podman_http_error(
                response.status_code,
                response.content,
                resource="podman daemon",
                action="rootless verification",
            )

        try:
            info = response.json()
        except ValueError as exc:
            raise PodmanUnavailableError(
                "Local Podman daemon returned an invalid info response."
            ) from exc

        host_info = info.get("host") if isinstance(info, dict) else None
        security_info = host_info.get("security") if isinstance(host_info, dict) else None
        is_rootless = security_info.get("rootless") if isinstance(security_info, dict) else None
        if is_rootless is not True:
            raise RootlessRequiredError(
                "Connected Podman daemon is not running in rootless mode; rootful daemons are "
                "prohibited."
            )
        self._rootless_verified = True

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Any = None,
        content: bytes | None = None,
        headers: Mapping[str, str] | None = None,
        timeout_category: TimeoutCategory = "default",
        timeout_override: float | None = None,
        resource: str = "resource",
        action: str = "operation",
        raise_for_status: bool = True,
    ) -> httpx.Response:
        await self.verify_rootless()
        try:
            response = await self._client.request(
                method,
                self.build_path(path),
                params=params,
                json=json_body,
                content=content,
                headers=headers,
                timeout=self._resolve_timeout(timeout_category, timeout_override),
            )
        except asyncio.CancelledError as exc:
            raise OperationCancelledError(
                "The Podman operation was cancelled by the client."
            ) from exc
        except DomainError:
            raise
        except Exception as exc:
            self._rootless_verified = False
            raise translate_transport_error(exc) from exc

        if raise_for_status and response.status_code >= 300:
            raise translate_podman_http_error(
                response.status_code,
                response.content,
                resource=resource,
                action=action,
            )
        return response

    @asynccontextmanager
    async def stream(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Any = None,
        content: bytes | None = None,
        headers: Mapping[str, str] | None = None,
        timeout_category: TimeoutCategory = "default",
        timeout_override: float | None = None,
        resource: str = "resource",
        action: str = "operation",
    ) -> AsyncIterator[httpx.Response]:
        await self.verify_rootless()
        try:
            async with self._client.stream(
                method,
                self.build_path(path),
                params=params,
                json=json_body,
                content=content,
                headers=headers,
                timeout=self._resolve_timeout(timeout_category, timeout_override),
            ) as response:
                if response.status_code >= 300:
                    body = await response.aread()
                    raise translate_podman_http_error(
                        response.status_code,
                        body,
                        resource=resource,
                        action=action,
                    )
                yield response
        except asyncio.CancelledError as exc:
            raise OperationCancelledError(
                "The Podman operation was cancelled by the client."
            ) from exc
        except DomainError:
            raise
        except Exception as exc:
            self._rootless_verified = False
            raise translate_transport_error(exc) from exc

    async def aclose(self) -> None:
        await self._client.aclose()
