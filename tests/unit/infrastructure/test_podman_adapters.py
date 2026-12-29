from __future__ import annotations

import json
import struct

import httpx
import pytest

from podman_mcp.domain.entities.container import ContainerCreateSpec
from podman_mcp.domain.exceptions import (
    BuildFailedError,
    InvalidResourceStateError,
    PodmanUnavailableError,
    ResourceConflictError,
    ResourceInUseError,
)
from podman_mcp.domain.value_objects.container_config import CommandArgs
from podman_mcp.domain.value_objects.identifiers import ContainerName, NetworkName, VolumeName
from podman_mcp.domain.value_objects.images import (
    ImageBuildTag,
    ImageReference,
    InlineDockerfile,
)
from podman_mcp.infrastructure.podman.adapters.container_adapter import PodmanContainerAdapter
from podman_mcp.infrastructure.podman.adapters.image_adapter import PodmanImageAdapter
from podman_mcp.infrastructure.podman.adapters.network_adapter import PodmanNetworkAdapter
from podman_mcp.infrastructure.podman.adapters.volume_adapter import PodmanVolumeAdapter
from podman_mcp.infrastructure.podman.client import PodmanSocketClient


def _inspect_json(name: str = "app", status: str = "running") -> dict[str, object]:
    return {
        "Id": "a" * 64,
        "Name": f"/{name}",
        "ImageName": "postgres:15",
        "Image": "sha256:" + "1" * 64,
        "Created": "2026-01-01T00:00:00Z",
        "RestartCount": 0,
        "State": {"Status": status, "Running": status == "running", "ExitCode": 0},
        "Config": {"Cmd": ["postgres"], "Env": ["A=1"], "Labels": {}},
        "Mounts": [],
        "NetworkSettings": {"Ports": {}, "Networks": {}},
    }


class TestPodmanContainerAdapter:
    async def test_image_exists_and_create_and_lifecycle_endpoints(self) -> None:
        recorded: list[tuple[str, str, dict[str, str]]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            recorded.append((request.method, request.url.path, dict(request.url.params)))
            raw_path = request.url.raw_path.decode("ascii").split("?", 1)[0]
            path = request.url.path
            if path == "/v5.0.0/libpod/info":
                return httpx.Response(200, json={"host": {"security": {"rootless": True}}})
            if raw_path == "/v5.0.0/libpod/images/postgres%3A15/exists":
                return httpx.Response(204)
            if raw_path == "/v5.0.0/libpod/images/missing%3A1/exists":
                return httpx.Response(404)
            if path == "/v5.0.0/libpod/containers/create":
                body = json.loads(request.content.decode("utf-8"))
                assert body["name"] == "app"
                return httpx.Response(201, json={"Id": "a" * 64, "Warnings": []})
            if path == "/v5.0.0/libpod/containers/app/json":
                return httpx.Response(200, json=_inspect_json("app", "created"))
            if path == "/v5.0.0/libpod/containers/app/start":
                return httpx.Response(204)
            if path == "/v5.0.0/libpod/containers/app/stop":
                return httpx.Response(204)
            if path == "/v5.0.0/libpod/containers/app/restart":
                return httpx.Response(204)
            if path == "/v5.0.0/libpod/containers/app" and request.method == "DELETE":
                assert request.url.params.get("force") == "false"
                assert request.url.params.get("v") == "false"
                return httpx.Response(204)
            return httpx.Response(404, json={"message": "unexpected"})

        client = PodmanSocketClient(
            "/run/user/1000/podman/podman.sock",
            transport=httpx.MockTransport(handler),
            verify_socket_fs=False,
        )
        adapter = PodmanContainerAdapter(client)
        try:
            assert await adapter.image_exists("postgres:15") is True
            assert await adapter.image_exists("missing:1") is False

            spec = ContainerCreateSpec(
                name=ContainerName("app"),
                image=ImageReference("postgres:15"),
            )
            created = await adapter.create_container(spec)
            assert created.name == "app"

            await adapter.start_container("app")
            await adapter.stop_container("app", timeout_seconds=25)
            await adapter.restart_container("app", timeout_seconds=12)
            await adapter.remove_container("app")

            stop_calls = [p for m, u, p in recorded if u.endswith("/stop")]
            assert stop_calls == [{"t": "25"}]
        finally:
            await client.aclose()

    async def test_maps_304_conflict_and_unavailable(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/v5.0.0/libpod/info":
                return httpx.Response(200, json={"host": {"security": {"rootless": True}}})
            if request.url.path.endswith("/start"):
                return httpx.Response(304)
            if request.url.path.endswith("/create"):
                return httpx.Response(409, json={"cause": "container name already exists"})
            raise httpx.ConnectError("down")

        client = PodmanSocketClient(
            "/run/user/1000/podman/podman.sock",
            transport=httpx.MockTransport(handler),
            verify_socket_fs=False,
        )
        adapter = PodmanContainerAdapter(client)
        try:
            with pytest.raises(InvalidResourceStateError):
                await adapter.start_container("app")
            with pytest.raises(ResourceConflictError):
                await adapter.create_container(
                    ContainerCreateSpec(
                        name=ContainerName("app"),
                        image=ImageReference("postgres:15"),
                    )
                )
            with pytest.raises(PodmanUnavailableError):
                await adapter.list_containers()
        finally:
            await client.aclose()

    async def test_get_logs_and_exec_command(self) -> None:
        frame = struct.pack(">BxxxI", 1, 6) + b"hello\n"
        captured_timeout: list[float] = []

        async def fake_hijack(
            *,
            socket_path: str,
            api_path: str,
            payload: bytes,
            timeout_seconds: float,
            max_output_bytes: int,
        ) -> tuple[str, str, bool]:
            captured_timeout.append(timeout_seconds)
            assert api_path == "/v5.0.0/libpod/exec/exec-1/start"
            return ("exec-out\n", "", False)

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/v5.0.0/libpod/info":
                return httpx.Response(200, json={"host": {"security": {"rootless": True}}})
            if path == "/v5.0.0/libpod/containers/app/logs":
                assert request.url.params.get("tail") == "50"
                assert request.url.params.get("follow") == "false"
                return httpx.Response(200, content=frame)
            if path == "/v5.0.0/libpod/containers/app/exec":
                return httpx.Response(201, json={"Id": "exec-1"})
            if path == "/v5.0.0/libpod/exec/exec-1/json":
                return httpx.Response(200, json={"ExitCode": 0, "Running": False})
            return httpx.Response(404)

        client = PodmanSocketClient(
            "/run/user/1000/podman/podman.sock",
            transport=httpx.MockTransport(handler),
            verify_socket_fs=False,
        )
        adapter = PodmanContainerAdapter(client, exec_stream_runner=fake_hijack)
        try:
            logs = await adapter.get_logs("app", tail=50)
            assert logs.lines == ("hello",)
            assert logs.truncated is False

            exec_res = await adapter.exec_command(
                "app",
                command=CommandArgs.from_sequence(["echo", "hi"]),
                timeout_seconds=12.0,
            )
            assert exec_res.exit_code == 0
            assert exec_res.stdout == "exec-out\n"
            assert captured_timeout == [12.0]
        finally:
            await client.aclose()


class TestPodmanImageAdapter:
    async def test_pull_build_inspect_and_remove_endpoints(self) -> None:
        progress_events: list[str] = []

        class _Progress:
            async def report(
                self, progress: float, total: float | None = None, message: str | None = None
            ) -> None:
                if message:
                    progress_events.append(message)

        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/v5.0.0/libpod/info":
                return httpx.Response(200, json={"host": {"security": {"rootless": True}}})
            if path == "/v5.0.0/libpod/images/pull":
                ndjson = '{"stream":"Trying to pull..."}\n{"id":"sha256:' + "a" * 64 + '"}\n'
                return httpx.Response(200, content=ndjson.encode("utf-8"))
            if path == "/v5.0.0/libpod/build":
                if request.url.params.get("t") == "bad:v1":
                    err_line = json.dumps({"error": "STEP 1 failed at /home/alice/x"}) + "\n"
                    return httpx.Response(200, content=err_line.encode("utf-8"))
                ok_ndjson = '{"stream":"STEP 1/1: FROM alpine"}\n{"stream":"COMMIT app:v1"}\n'
                return httpx.Response(200, content=ok_ndjson.encode("utf-8"))
            if path.startswith("/v5.0.0/libpod/images/") and path.endswith("/json"):
                return httpx.Response(
                    200,
                    json={
                        "Id": "sha256:" + "b" * 64,
                        "RepoTags": ["app:v1"],
                        "Size": 100,
                        "Created": "2026-01-01T00:00:00Z",
                        "Architecture": "amd64",
                        "Os": "linux",
                        "Config": {},
                    },
                )
            if request.method == "DELETE" and path.startswith("/v5.0.0/libpod/images/"):
                assert request.url.params.get("force") == "false"
                if "inuse" in path:
                    return httpx.Response(409, json={"cause": "image is in use by a container"})
                return httpx.Response(200, json={})
            return httpx.Response(404)

        client = PodmanSocketClient(
            "/run/user/1000/podman/podman.sock",
            transport=httpx.MockTransport(handler),
            verify_socket_fs=False,
        )
        adapter = PodmanImageAdapter(client)
        try:
            pulled = await adapter.pull_image(
                "alpine:3.20",
                normalized_reference="docker.io/library/alpine:3.20",
                progress=_Progress(),
            )
            assert pulled.short_id == "a" * 12

            built = await adapter.build_image(
                ImageBuildTag("app:v1"),
                InlineDockerfile("FROM alpine:3.20\n"),
                progress=_Progress(),
            )
            assert built.reference == "app:v1"
            assert len(progress_events) >= 2

            with pytest.raises(BuildFailedError) as exc_info:
                await adapter.build_image(
                    ImageBuildTag("bad:v1"),
                    InlineDockerfile("FROM alpine:3.20\n"),
                )
            assert "/home/alice" not in exc_info.value.message

            await adapter.remove_image("app:v1")
            with pytest.raises(ResourceInUseError):
                await adapter.remove_image("inuse:v1")
        finally:
            await client.aclose()


class TestPodmanVolumeAndNetworkAdapters:
    async def test_volume_and_network_adapter_endpoints(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/v5.0.0/libpod/info":
                return httpx.Response(200, json={"host": {"security": {"rootless": True}}})
            if path == "/v5.0.0/libpod/volumes/pg_data/exists":
                return httpx.Response(404)
            if path == "/v5.0.0/libpod/volumes/create":
                return httpx.Response(
                    201,
                    json={"Name": "pg_data", "Driver": "local", "Scope": "local"},
                )
            if path == "/v5.0.0/libpod/volumes/inuse" and request.method == "DELETE":
                assert request.url.params.get("force") == "false"
                return httpx.Response(409, json={"cause": "volume is being used by a container"})
            if path == "/v5.0.0/libpod/volumes/pg_data" and request.method == "DELETE":
                assert request.url.params.get("force") == "false"
                return httpx.Response(204)
            if path == "/v5.0.0/libpod/networks/dev-net/exists":
                return httpx.Response(404)
            if path == "/v5.0.0/libpod/networks/create":
                return httpx.Response(
                    200,
                    json={"id": "n1", "name": "dev-net", "driver": "bridge", "internal": False},
                )
            if path == "/v5.0.0/libpod/networks/inuse-net" and request.method == "DELETE":
                assert request.url.params.get("force") == "false"
                return httpx.Response(409, json={"cause": "network has active containers"})
            if path == "/v5.0.0/libpod/networks/dev-net" and request.method == "DELETE":
                assert request.url.params.get("force") == "false"
                return httpx.Response(200, json=[])
            return httpx.Response(404)

        client = PodmanSocketClient(
            "/run/user/1000/podman/podman.sock",
            transport=httpx.MockTransport(handler),
            verify_socket_fs=False,
        )
        v_adapter = PodmanVolumeAdapter(client)
        n_adapter = PodmanNetworkAdapter(client)
        try:
            vol = await v_adapter.create_volume(VolumeName("pg_data"))
            assert vol.name == "pg_data"
            await v_adapter.remove_volume("pg_data")
            with pytest.raises(ResourceInUseError):
                await v_adapter.remove_volume("inuse")

            net = await n_adapter.create_network(NetworkName("dev-net"))
            assert net.name == "dev-net"
            await n_adapter.remove_network("dev-net")
            with pytest.raises(ResourceInUseError):
                await n_adapter.remove_network("inuse-net")
        finally:
            await client.aclose()
