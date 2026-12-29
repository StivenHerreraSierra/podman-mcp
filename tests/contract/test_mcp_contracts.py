from __future__ import annotations

import json
from typing import Any

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.types import TextContent

from podman_mcp.domain.exceptions import PodmanUnavailableError
from podman_mcp.domain.services.pagination import PaginationService
from podman_mcp.domain.services.redactor import SecretRedactor
from podman_mcp.domain.use_cases.containers.create_container import CreateContainerUseCase
from podman_mcp.domain.use_cases.containers.exec_command import ExecContainerCommandUseCase
from podman_mcp.domain.use_cases.containers.get_logs import GetContainerLogsUseCase
from podman_mcp.domain.use_cases.containers.inspect_container import InspectContainerUseCase
from podman_mcp.domain.use_cases.containers.lifecycle import (
    RemoveContainerUseCase,
    RestartContainerUseCase,
    StartContainerUseCase,
    StopContainerUseCase,
)
from podman_mcp.domain.use_cases.containers.list_containers import ListContainersUseCase
from podman_mcp.domain.use_cases.images.build_image import BuildImageUseCase
from podman_mcp.domain.use_cases.images.inspect_image import InspectImageUseCase
from podman_mcp.domain.use_cases.images.list_images import ListImagesUseCase
from podman_mcp.domain.use_cases.images.pull_image import PullImageUseCase
from podman_mcp.domain.use_cases.images.remove_image import RemoveImageUseCase
from podman_mcp.domain.use_cases.networks.create_network import CreateNetworkUseCase
from podman_mcp.domain.use_cases.networks.inspect_network import InspectNetworkUseCase
from podman_mcp.domain.use_cases.networks.list_networks import ListNetworksUseCase
from podman_mcp.domain.use_cases.networks.remove_network import RemoveNetworkUseCase
from podman_mcp.domain.use_cases.volumes.create_volume import CreateVolumeUseCase
from podman_mcp.domain.use_cases.volumes.inspect_volume import InspectVolumeUseCase
from podman_mcp.domain.use_cases.volumes.list_volumes import ListVolumesUseCase
from podman_mcp.domain.use_cases.volumes.remove_volume import RemoveVolumeUseCase
from podman_mcp.infrastructure.mcp.server import (
    ContainerToolDeps,
    ImageToolDeps,
    NetworkToolDeps,
    VolumeToolDeps,
    create_mcp_server,
)
from tests.fakes.container_fake import FakeContainerPort
from tests.fakes.image_fake import FakeImagePort
from tests.fakes.network_fake import FakeNetworkPort
from tests.fakes.volume_fake import FakeVolumePort

EXPECTED_22_TOOLS: frozenset[str] = frozenset(
    {
        # 9 Container tools
        "list_containers",
        "create_container",
        "inspect_container",
        "start_container",
        "stop_container",
        "restart_container",
        "remove_container",
        "get_container_logs",
        "exec_container_command",
        # 5 Image tools
        "list_images",
        "inspect_image",
        "pull_image",
        "build_image",
        "remove_image",
        # 4 Volume tools
        "list_volumes",
        "inspect_volume",
        "create_volume",
        "remove_volume",
        # 4 Network tools
        "list_networks",
        "inspect_network",
        "create_network",
        "remove_network",
    }
)


def _build_full_server(*, error: Exception | None = None) -> MCPServer:
    c_port = FakeContainerPort(local_images={"alpine:3.20"}, error=error)
    i_port = FakeImagePort(error=error)
    v_port = FakeVolumePort(error=error)
    n_port = FakeNetworkPort(error=error)
    redactor = SecretRedactor()
    pagination = PaginationService(default_page_limit=20, max_page_limit=100)
    return create_mcp_server(
        container_deps=ContainerToolDeps(
            list_containers=ListContainersUseCase(c_port, pagination),
            create_container=CreateContainerUseCase(c_port),
            inspect_container=InspectContainerUseCase(c_port, redactor),
            start_container=StartContainerUseCase(c_port),
            stop_container=StopContainerUseCase(c_port),
            restart_container=RestartContainerUseCase(c_port),
            remove_container=RemoveContainerUseCase(c_port),
            get_container_logs=GetContainerLogsUseCase(c_port, redactor),
            exec_container_command=ExecContainerCommandUseCase(c_port, redactor),
        ),
        image_deps=ImageToolDeps(
            list_images=ListImagesUseCase(i_port, pagination),
            inspect_image=InspectImageUseCase(i_port, redactor),
            pull_image=PullImageUseCase(i_port),
            build_image=BuildImageUseCase(i_port, redactor),
            remove_image=RemoveImageUseCase(i_port),
        ),
        volume_deps=VolumeToolDeps(
            list_volumes=ListVolumesUseCase(v_port, pagination),
            inspect_volume=InspectVolumeUseCase(v_port, redactor),
            create_volume=CreateVolumeUseCase(v_port),
            remove_volume=RemoveVolumeUseCase(v_port),
        ),
        network_deps=NetworkToolDeps(
            list_networks=ListNetworksUseCase(n_port, pagination),
            inspect_network=InspectNetworkUseCase(n_port, redactor),
            create_network=CreateNetworkUseCase(n_port),
            remove_network=RemoveNetworkUseCase(n_port),
        ),
        redactor=redactor,
    )


def _parse(call_result: Any) -> dict[str, Any]:
    first = call_result.content[0]
    assert isinstance(first, TextContent)
    data: dict[str, Any] = json.loads(first.text)
    return data


class TestMcpContracts:
    async def test_registers_exact_22_tools_with_english_descriptions_and_schemas(self) -> None:
        server = _build_full_server()
        tools = await server.list_tools()
        names = {t.name for t in tools}

        assert len(tools) == 22
        assert names == EXPECTED_22_TOOLS

        for tool in tools:
            assert tool.description is not None and len(tool.description.strip()) > 10
            assert tool.description.isascii()
            assert tool.input_schema.get("type") == "object"
            assert tool.output_schema is not None

    @pytest.mark.parametrize(
        ("tool_name", "args"),
        [
            ("get_container_logs", {"container": "app", "tail": 0}),
            ("list_containers", {"limit": 999}),
            ("list_images", {"limit": 999}),
            ("list_volumes", {"limit": 999}),
            ("list_networks", {"limit": 999}),
            (
                "create_container",
                {
                    "name": "app",
                    "image": "alpine:3.20",
                    "ports": [{"container_port": 80, "host_port": 0}],
                },
            ),
            (
                "create_container",
                {
                    "name": "app",
                    "image": "alpine:3.20",
                    "ports": [{"container_port": 80, "host_port": 8080, "protocol": "icmp"}],
                },
            ),
        ],
    )
    async def test_out_of_range_and_invalid_inputs_return_tool_error_envelope(
        self, tool_name: str, args: dict[str, Any]
    ) -> None:
        server = _build_full_server()
        payload = _parse(await server.call_tool(tool_name, args))
        assert payload["ok"] is False
        assert payload["error"]["code"] == "VALIDATION_ERROR"
        assert payload["error"]["retryable"] is False

    @pytest.mark.parametrize(
        ("tool_name", "args"),
        [
            ("stop_container", {"container": "app"}),
            ("stop_container", {"container": "app", "confirm": False}),
            ("remove_container", {"container": "app"}),
            ("remove_container", {"container": "app", "confirm": False}),
            ("remove_image", {"image": "alpine:3.20"}),
            ("remove_image", {"image": "alpine:3.20", "confirm": False}),
            ("remove_volume", {"name": "pg_data"}),
            ("remove_volume", {"name": "pg_data", "confirm": False}),
            ("remove_network", {"network": "dev-net"}),
            ("remove_network", {"network": "dev-net", "confirm": False}),
        ],
    )
    async def test_all_5_destructive_tools_require_explicit_confirmation(
        self, tool_name: str, args: dict[str, Any]
    ) -> None:
        server = _build_full_server()
        payload = _parse(await server.call_tool(tool_name, args))
        assert payload["ok"] is False
        assert payload["error"]["code"] == "CONFIRMATION_REQUIRED"

    @pytest.mark.parametrize("bad_id", ["app*", "app?", "../etc", "app;whoami", ""])
    @pytest.mark.parametrize(
        ("tool_name", "base_args", "target_key"),
        [
            ("create_container", {"image": "alpine:3.20"}, "name"),
            ("inspect_container", {}, "container"),
            ("start_container", {}, "container"),
            ("stop_container", {"confirm": True}, "container"),
            ("restart_container", {}, "container"),
            ("remove_container", {"confirm": True}, "container"),
            ("get_container_logs", {}, "container"),
            ("exec_container_command", {"command": ["echo", "ok"]}, "container"),
            ("inspect_image", {}, "image"),
            ("pull_image", {}, "reference"),
            ("build_image", {"dockerfile": "FROM alpine:3.20\n"}, "tag"),
            ("remove_image", {"confirm": True}, "image"),
            ("inspect_volume", {}, "name"),
            ("create_volume", {}, "name"),
            ("remove_volume", {"confirm": True}, "name"),
            ("inspect_network", {}, "network"),
            ("create_network", {}, "name"),
            ("remove_network", {"confirm": True}, "network"),
        ],
    )
    async def test_rejects_wildcards_traversal_and_shell_metachars_across_all_identifiers(
        self, tool_name: str, base_args: dict[str, Any], target_key: str, bad_id: str
    ) -> None:
        server = _build_full_server()
        args = {**base_args, target_key: bad_id}
        payload = _parse(await server.call_tool(tool_name, args))
        assert payload["ok"] is False
        assert payload["error"]["code"] == "VALIDATION_ERROR"

    @pytest.mark.parametrize(
        ("tool_name", "args"),
        [
            ("inspect_container", {"container": "tcp://10.0.0.5:2375"}),
            ("pull_image", {"reference": "https://ghcr.io/org/app:v1"}),
            ("remove_volume", {"name": "ssh://user@remote/vol", "confirm": True}),
            ("inspect_network", {"network": "ssh://user@remote/net"}),
        ],
    )
    async def test_rejects_remote_host_uris_with_remote_host_unsupported(
        self, tool_name: str, args: dict[str, Any]
    ) -> None:
        server = _build_full_server()
        payload = _parse(await server.call_tool(tool_name, args))
        assert payload["ok"] is False
        assert payload["error"]["code"] == "REMOTE_HOST_UNSUPPORTED"

    @pytest.mark.parametrize(
        ("tool_name", "args"),
        [
            ("list_containers", {}),
            ("create_container", {"name": "app", "image": "alpine:3.20"}),
            ("inspect_container", {"container": "app"}),
            ("start_container", {"container": "app"}),
            ("stop_container", {"container": "app", "confirm": True}),
            ("restart_container", {"container": "app"}),
            ("remove_container", {"container": "app", "confirm": True}),
            ("get_container_logs", {"container": "app"}),
            ("exec_container_command", {"container": "app", "command": ["echo", "ok"]}),
            ("list_images", {}),
            ("inspect_image", {"image": "alpine:3.20"}),
            ("pull_image", {"reference": "alpine:3.20"}),
            ("build_image", {"tag": "app:v1", "dockerfile": "FROM alpine:3.20\n"}),
            ("remove_image", {"image": "alpine:3.20", "confirm": True}),
            ("list_volumes", {}),
            ("inspect_volume", {"name": "pg_data"}),
            ("create_volume", {"name": "pg_data"}),
            ("remove_volume", {"name": "pg_data", "confirm": True}),
            ("list_networks", {}),
            ("inspect_network", {"network": "dev-net"}),
            ("create_network", {"name": "dev-net"}),
            ("remove_network", {"network": "dev-net", "confirm": True}),
        ],
    )
    async def test_all_22_tools_return_sanitized_podman_unavailable(
        self, tool_name: str, args: dict[str, Any]
    ) -> None:
        server = _build_full_server(
            error=PodmanUnavailableError(
                "Cannot connect to /run/user/1000/podman/podman.sock at /home/alice"
            )
        )
        payload = _parse(await server.call_tool(tool_name, args))
        assert payload["ok"] is False
        assert payload["error"]["code"] == "PODMAN_UNAVAILABLE"
        assert payload["error"]["retryable"] is True
        msg = payload["error"]["message"]
        assert "Traceback" not in msg
        assert "/home/alice" not in msg
        assert "/run/user/1000" not in msg
