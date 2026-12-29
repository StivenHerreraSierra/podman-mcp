from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from mcp.types import TextContent

from podman_mcp.domain.exceptions import OperationCancelledError, OperationTimeoutError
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
from podman_mcp.infrastructure.mcp.server import (
    ContainerToolDeps,
    ImageToolDeps,
    create_mcp_server,
)
from tests.fakes.container_fake import FakeContainerPort
from tests.fakes.image_fake import FakeImagePort


def _parse(call_result: Any) -> dict[str, Any]:
    first = call_result.content[0]
    assert isinstance(first, TextContent)
    data: dict[str, Any] = json.loads(first.text)
    return data


class TestConcurrencyAndCancellation:
    async def test_list_containers_completes_while_pull_and_build_are_in_flight(self) -> None:
        c_port = FakeContainerPort()
        i_port = FakeImagePort(delay_seconds=0.35)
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

        pull_task = asyncio.create_task(
            server.call_tool("pull_image", {"reference": "alpine:3.20"})
        )
        build_task = asyncio.create_task(
            server.call_tool(
                "build_image",
                {"tag": "slow-app:v1", "dockerfile": "FROM alpine:3.20\n"},
            )
        )
        await asyncio.sleep(0.02)

        t0 = time.monotonic()
        list_result = _parse(await server.call_tool("list_containers", {}))
        elapsed = time.monotonic() - t0

        assert list_result["ok"] is True
        assert elapsed < 0.25
        assert not pull_task.done()
        assert not build_task.done()

        pull_res, build_res = await asyncio.gather(pull_task, build_task)
        assert _parse(pull_res)["ok"] is True
        assert _parse(build_res)["ok"] is True

    async def test_cancellation_and_timeout_error_envelopes(self) -> None:
        c_port = FakeContainerPort()
        i_port = FakeImagePort(error=OperationCancelledError("cancelled by client"))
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

        cancelled = _parse(await server.call_tool("pull_image", {"reference": "alpine:3.20"}))
        assert cancelled["ok"] is False
        assert cancelled["error"]["code"] == "OPERATION_CANCELLED"
        assert cancelled["error"]["retryable"] is False

        i_port.set_error(OperationTimeoutError("pull exceeded 300s timeout"))
        timed_out = _parse(await server.call_tool("pull_image", {"reference": "alpine:3.20"}))
        assert timed_out["ok"] is False
        assert timed_out["error"]["code"] == "OPERATION_TIMEOUT"
        assert timed_out["error"]["retryable"] is True
