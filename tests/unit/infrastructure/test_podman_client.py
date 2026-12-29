from __future__ import annotations

import asyncio

import httpx
import pytest

from podman_mcp.domain.exceptions import (
    OperationCancelledError,
    OperationTimeoutError,
    PodmanRuntimeError,
    PodmanUnavailableError,
    ResourceConflictError,
    ResourceNotFoundError,
    RootlessRequiredError,
)
from podman_mcp.infrastructure.podman.client import PodmanSocketClient, TimeoutConfig


class TestPodmanSocketClient:
    async def test_verifies_rootless_info_once_and_caches(self) -> None:
        calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request.url.path)
            if request.url.path == "/v5.0.0/libpod/info":
                return httpx.Response(200, json={"host": {"security": {"rootless": True}}})
            return httpx.Response(200, json=[])

        client = PodmanSocketClient(
            "/run/user/1000/podman/podman.sock",
            transport=httpx.MockTransport(handler),
            verify_socket_fs=False,
        )
        try:
            r1 = await client.request("GET", "/containers/json")
            r2 = await client.request("GET", "/containers/json")
            assert r1.json() == []
            assert r2.json() == []
            assert calls.count("/v5.0.0/libpod/info") == 1
        finally:
            await client.aclose()

    async def test_rejects_rootful_daemon_from_info(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"host": {"security": {"rootless": False}}})

        client = PodmanSocketClient(
            "/run/user/1000/podman/podman.sock",
            transport=httpx.MockTransport(handler),
            verify_socket_fs=False,
        )
        try:
            with pytest.raises(RootlessRequiredError):
                await client.request("GET", "/containers/json")
        finally:
            await client.aclose()

    async def test_translates_connect_error_to_podman_unavailable(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("No such file or directory")

        client = PodmanSocketClient(
            "/run/user/1000/podman/missing.sock",
            transport=httpx.MockTransport(handler),
            verify_socket_fs=False,
        )
        try:
            with pytest.raises(PodmanUnavailableError):
                await client.request("GET", "/containers/json")
        finally:
            await client.aclose()

    async def test_translates_timeout_to_operation_timeout(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/v5.0.0/libpod/info":
                return httpx.Response(200, json={"host": {"security": {"rootless": True}}})
            raise httpx.ReadTimeout("timed out")

        client = PodmanSocketClient(
            "/run/user/1000/podman/podman.sock",
            timeouts=TimeoutConfig(default=1.0, exec=2.0, pull=3.0, build=4.0),
            transport=httpx.MockTransport(handler),
            verify_socket_fs=False,
        )
        try:
            with pytest.raises(OperationTimeoutError):
                await client.request("GET", "/containers/json", timeout_category="default")
        finally:
            await client.aclose()

    async def test_translates_cancellation_to_operation_cancelled(self) -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/v5.0.0/libpod/info":
                return httpx.Response(200, json={"host": {"security": {"rootless": True}}})
            raise asyncio.CancelledError()

        client = PodmanSocketClient(
            "/run/user/1000/podman/podman.sock",
            transport=httpx.MockTransport(handler),
            verify_socket_fs=False,
        )
        try:
            with pytest.raises(OperationCancelledError):
                await client.request("GET", "/containers/json")
        finally:
            await client.aclose()

    async def test_translates_http_error_statuses(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/v5.0.0/libpod/info":
                return httpx.Response(200, json={"host": {"security": {"rootless": True}}})
            if request.url.path.endswith("/missing"):
                return httpx.Response(404, json={"cause": "no such container", "message": "404"})
            if request.url.path.endswith("/conflict"):
                return httpx.Response(409, json={"cause": "already exists", "message": "409"})
            return httpx.Response(500, json={"message": "boom /home/alice/secret"})

        client = PodmanSocketClient(
            "/run/user/1000/podman/podman.sock",
            transport=httpx.MockTransport(handler),
            verify_socket_fs=False,
        )
        try:
            with pytest.raises(ResourceNotFoundError):
                await client.request("GET", "/containers/missing")
            with pytest.raises(ResourceConflictError):
                await client.request("POST", "/containers/conflict")
            with pytest.raises(PodmanRuntimeError) as exc_info:
                await client.request("GET", "/containers/boom")
            assert "/home/alice" not in exc_info.value.message
        finally:
            await client.aclose()
