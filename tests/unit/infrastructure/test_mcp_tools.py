from __future__ import annotations

import json
from typing import Any

from mcp.types import TextContent

from podman_mcp.domain.exceptions import PodmanUnavailableError
from podman_mcp.domain.services.pagination import PaginationService
from podman_mcp.domain.services.redactor import REDACTED, SecretRedactor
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


def _extract_payload(call_result: Any) -> dict[str, Any]:
    first = call_result.content[0]
    assert isinstance(first, TextContent)
    parsed: dict[str, Any] = json.loads(first.text)
    return parsed


def _build_us1_server(port: FakeContainerPort) -> Any:
    redactor = SecretRedactor()
    pagination = PaginationService(default_page_limit=20, max_page_limit=100)
    deps = ContainerToolDeps(
        list_containers=ListContainersUseCase(port, pagination),
        create_container=CreateContainerUseCase(port),
        inspect_container=InspectContainerUseCase(port, redactor),
        start_container=StartContainerUseCase(port),
        stop_container=StopContainerUseCase(port),
        restart_container=RestartContainerUseCase(port),
        remove_container=RemoveContainerUseCase(port),
        get_container_logs=GetContainerLogsUseCase(port, redactor),
        exec_container_command=ExecContainerCommandUseCase(port, redactor),
    )
    return create_mcp_server(container_deps=deps, redactor=redactor)


class TestContainerLifecycleMcpTools:
    async def test_full_us1_tool_lifecycle_happy_path(self) -> None:
        port = FakeContainerPort(local_images={"postgres:15"})
        server = _build_us1_server(port)

        created = _extract_payload(
            await server.call_tool(
                "create_container",
                {
                    "name": "app",
                    "image": "postgres:15",
                    "env": {"APP_ENV": "dev", "POSTGRES_PASSWORD": "secret"},
                    "ports": [{"container_port": 5432, "host_port": 5432}],
                },
            )
        )
        assert created["ok"] is True
        assert created["data"]["name"] == "app"
        assert created["data"]["started"] is True

        listed = _extract_payload(await server.call_tool("list_containers", {}))
        assert listed["ok"] is True
        assert listed["data"]["pagination"]["total"] == 1

        inspected = _extract_payload(
            await server.call_tool("inspect_container", {"container": "app"})
        )
        assert inspected["ok"] is True
        assert inspected["data"]["env"]["POSTGRES_PASSWORD"] == REDACTED

        stopped = _extract_payload(
            await server.call_tool("stop_container", {"container": "app", "confirm": True})
        )
        assert stopped["ok"] is True
        assert stopped["data"]["state"] == "stopped"

        started = _extract_payload(await server.call_tool("start_container", {"container": "app"}))
        assert started["ok"] is True
        assert started["data"]["state"] == "running"

        restarted = _extract_payload(
            await server.call_tool("restart_container", {"container": "app"})
        )
        assert restarted["ok"] is True
        assert restarted["data"]["state"] == "running"

        await server.call_tool("stop_container", {"container": "app", "confirm": True})
        removed = _extract_payload(
            await server.call_tool("remove_container", {"container": "app", "confirm": True})
        )
        assert removed["ok"] is True
        assert removed["data"]["removed"] is True

    async def test_us1_validation_and_domain_errors(self) -> None:
        port = FakeContainerPort(local_images={"postgres:15"})
        server = _build_us1_server(port)

        missing_img = _extract_payload(
            await server.call_tool("create_container", {"name": "app", "image": "alpine:3.20"})
        )
        assert missing_img["ok"] is False
        assert missing_img["error"]["code"] == "IMAGE_NOT_LOCAL"

        bad_port = _extract_payload(
            await server.call_tool(
                "create_container",
                {
                    "name": "app",
                    "image": "postgres:15",
                    "ports": [{"container_port": 5432, "host_port": 0, "protocol": "icmp"}],
                },
            )
        )
        assert bad_port["ok"] is False
        assert bad_port["error"]["code"] == "VALIDATION_ERROR"

        no_confirm = _extract_payload(
            await server.call_tool("stop_container", {"container": "app", "confirm": False})
        )
        assert no_confirm["ok"] is False
        assert no_confirm["error"]["code"] == "CONFIRMATION_REQUIRED"

        wildcard = _extract_payload(
            await server.call_tool("inspect_container", {"container": "app*"})
        )
        assert wildcard["ok"] is False
        assert wildcard["error"]["code"] == "VALIDATION_ERROR"

    async def test_us1_infra_unavailable_error(self) -> None:
        port = FakeContainerPort(error=PodmanUnavailableError("socket unreachable"))
        server = _build_us1_server(port)

        for tool_name, args in [
            ("list_containers", {}),
            ("inspect_container", {"container": "app"}),
            ("start_container", {"container": "app"}),
            ("stop_container", {"container": "app", "confirm": True}),
            ("restart_container", {"container": "app"}),
            ("remove_container", {"container": "app", "confirm": True}),
        ]:
            result = _extract_payload(await server.call_tool(tool_name, args))
            assert result["ok"] is False
            assert result["error"]["code"] == "PODMAN_UNAVAILABLE"
            assert result["error"]["retryable"] is True

    async def test_us2_logs_and_exec_mcp_tools(self) -> None:
        port = FakeContainerPort(
            local_images={"alpine:3.20"},
            logs_by_container={"app": ["started", "password=topsecret"]},
            exec_response=(0, "ok password=secret\n", ""),
        )
        server = _build_us1_server(port)
        await server.call_tool("create_container", {"name": "app", "image": "alpine:3.20"})

        logs = _extract_payload(await server.call_tool("get_container_logs", {"container": "app"}))
        assert logs["ok"] is True
        assert logs["data"]["returned_lines"] == 2
        assert all("topsecret" not in line for line in logs["data"]["lines"])

        bad_tail = _extract_payload(
            await server.call_tool("get_container_logs", {"container": "app", "tail": 0})
        )
        assert bad_tail["ok"] is False
        assert bad_tail["error"]["code"] == "VALIDATION_ERROR"

        exec_ok = _extract_payload(
            await server.call_tool(
                "exec_container_command", {"container": "app", "command": ["echo", "ok"]}
            )
        )
        assert exec_ok["ok"] is True
        assert exec_ok["data"]["exit_code"] == 0
        assert "secret" not in exec_ok["data"]["stdout"]

        await server.call_tool("stop_container", {"container": "app", "confirm": True})
        exec_stopped = _extract_payload(
            await server.call_tool(
                "exec_container_command", {"container": "app", "command": ["echo", "ok"]}
            )
        )
        assert exec_stopped["ok"] is False
        assert exec_stopped["error"]["code"] == "INVALID_STATE"

        port.set_error(PodmanUnavailableError("down"))
        logs_err = _extract_payload(
            await server.call_tool("get_container_logs", {"container": "app"})
        )
        assert logs_err["error"]["code"] == "PODMAN_UNAVAILABLE"


class TestImageMcpTools:
    async def test_us3_image_tools_happy_validation_and_infra_errors(self) -> None:
        c_port = FakeContainerPort()
        i_port = FakeImagePort()
        redactor = SecretRedactor()
        pagination = PaginationService()
        server = create_mcp_server(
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
            redactor=redactor,
        )

        pulled = _extract_payload(
            await server.call_tool("pull_image", {"reference": "postgres:15"})
        )
        assert pulled["ok"] is True
        assert pulled["data"]["normalized_reference"] == "docker.io/library/postgres:15"

        built = _extract_payload(
            await server.call_tool(
                "build_image",
                {"tag": "app:v1", "dockerfile": "FROM alpine:3.20\nRUN echo ok\n"},
            )
        )
        assert built["ok"] is True
        assert built["data"]["name"] == "app"

        listed = _extract_payload(await server.call_tool("list_images", {}))
        assert listed["ok"] is True
        assert listed["data"]["pagination"]["total"] == 2

        inspected = _extract_payload(await server.call_tool("inspect_image", {"image": "app:v1"}))
        assert inspected["ok"] is True

        no_confirm = _extract_payload(
            await server.call_tool("remove_image", {"image": "app:v1", "confirm": False})
        )
        assert no_confirm["ok"] is False
        assert no_confirm["error"]["code"] == "CONFIRMATION_REQUIRED"

        removed = _extract_payload(
            await server.call_tool("remove_image", {"image": "app:v1", "confirm": True})
        )
        assert removed["ok"] is True

        i_port.set_error(PodmanUnavailableError("down"))
        err = _extract_payload(await server.call_tool("list_images", {}))
        assert err["ok"] is False
        assert err["error"]["code"] == "PODMAN_UNAVAILABLE"


class TestVolumeAndNetworkMcpTools:
    async def test_us4_volume_and_network_tools_happy_validation_and_infra_errors(self) -> None:
        c_port = FakeContainerPort()
        i_port = FakeImagePort()
        v_port = FakeVolumePort()
        n_port = FakeNetworkPort()
        redactor = SecretRedactor()
        pagination = PaginationService()
        server = create_mcp_server(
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

        # Volumes
        v_created = _extract_payload(await server.call_tool("create_volume", {"name": "pg_data"}))
        assert v_created["ok"] is True
        v_list = _extract_payload(await server.call_tool("list_volumes", {}))
        assert v_list["data"]["pagination"]["total"] == 1
        v_insp = _extract_payload(await server.call_tool("inspect_volume", {"name": "pg_data"}))
        assert v_insp["ok"] is True
        v_bad = _extract_payload(
            await server.call_tool("remove_volume", {"name": "data*", "confirm": True})
        )
        assert v_bad["error"]["code"] == "VALIDATION_ERROR"
        v_rm = _extract_payload(
            await server.call_tool("remove_volume", {"name": "pg_data", "confirm": True})
        )
        assert v_rm["ok"] is True

        # Networks
        n_created = _extract_payload(await server.call_tool("create_network", {"name": "dev-net"}))
        assert n_created["ok"] is True
        n_list = _extract_payload(await server.call_tool("list_networks", {}))
        assert n_list["data"]["pagination"]["total"] == 1
        n_insp = _extract_payload(await server.call_tool("inspect_network", {"network": "dev-net"}))
        assert n_insp["ok"] is True
        n_no_confirm = _extract_payload(
            await server.call_tool("remove_network", {"network": "dev-net", "confirm": False})
        )
        assert n_no_confirm["error"]["code"] == "CONFIRMATION_REQUIRED"
        n_rm = _extract_payload(
            await server.call_tool("remove_network", {"network": "dev-net", "confirm": True})
        )
        assert n_rm["ok"] is True

        v_port.set_error(PodmanUnavailableError("down"))
        n_port.set_error(PodmanUnavailableError("down"))
        assert (
            _extract_payload(await server.call_tool("list_volumes", {}))["error"]["code"]
            == "PODMAN_UNAVAILABLE"
        )
        assert (
            _extract_payload(await server.call_tool("list_networks", {}))["error"]["code"]
            == "PODMAN_UNAVAILABLE"
        )
