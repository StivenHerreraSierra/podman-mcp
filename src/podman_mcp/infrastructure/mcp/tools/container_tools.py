from __future__ import annotations

import logging
from dataclasses import dataclass

from mcp.server.mcpserver import MCPServer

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
from podman_mcp.domain.value_objects.container_config import (
    ContainerPath,
    PortMapping,
    VolumeMount,
)
from podman_mcp.domain.value_objects.identifiers import VolumeName
from podman_mcp.infrastructure.mcp.error_handler import run_with_error_boundary
from podman_mcp.infrastructure.mcp.schemas.common import (
    PortMappingInput,
    ToolError,
    ToolSuccess,
    VolumeMountInput,
)
from podman_mcp.infrastructure.mcp.schemas.containers import (
    ContainerDetailsSchema,
    ContainerLogsData,
    ContainerStateChangeData,
    CreateContainerData,
    ExecCommandData,
    ListContainersData,
    RemoveContainerData,
)


@dataclass(frozen=True, slots=True)
class ContainerToolDeps:
    list_containers: ListContainersUseCase
    create_container: CreateContainerUseCase
    inspect_container: InspectContainerUseCase
    start_container: StartContainerUseCase
    stop_container: StopContainerUseCase
    restart_container: RestartContainerUseCase
    remove_container: RemoveContainerUseCase
    get_container_logs: GetContainerLogsUseCase
    exec_container_command: ExecContainerCommandUseCase


def register_container_tools(
    server: MCPServer,
    deps: ContainerToolDeps,
    *,
    redactor: SecretRedactor,
    logger: logging.Logger | None = None,
) -> None:
    """Register all 9 container management MCP tools on the given MCPServer instance."""

    @server.tool(
        name="list_containers",
        description="List local rootless Podman containers with bounded pagination.",
    )
    async def list_containers(
        all: bool = True,
        limit: int | None = None,
        offset: int = 0,
    ) -> ToolSuccess[ListContainersData] | ToolError:
        async def _op() -> ToolSuccess[ListContainersData]:
            page = await deps.list_containers.execute(
                all_containers=all, limit=limit, offset=offset
            )
            return ToolSuccess(
                message=f"Returned {page.returned} of {page.total} local containers.",
                data=ListContainersData.from_page(page),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="create_container",
        description=(
            "Create a local rootless container from an existing local image and start it "
            "in detached background mode by default. Does not auto-pull missing images."
        ),
    )
    async def create_container(
        name: str,
        image: str,
        command: list[str] | None = None,
        ports: list[PortMappingInput] | None = None,
        env: dict[str, str] | None = None,
        volumes: list[VolumeMountInput] | None = None,
        network: str | None = None,
        start: bool = True,
    ) -> ToolSuccess[CreateContainerData] | ToolError:
        async def _op() -> ToolSuccess[CreateContainerData]:
            domain_ports = [
                PortMapping.create(
                    container_port=p.container_port,
                    host_port=p.host_port,
                    protocol=p.protocol,
                    host_ip=p.host_ip,
                )
                for p in (ports or [])
            ]
            domain_volumes = [
                VolumeMount(
                    volume_name=VolumeName(v.volume_name),
                    target_path=ContainerPath(v.target_path),
                    read_only=v.read_only,
                )
                for v in (volumes or [])
            ]
            details = await deps.create_container.execute(
                name=name,
                image=image,
                command=command,
                ports=domain_ports,
                env=env,
                volumes=domain_volumes,
                network=network,
                start=start,
            )
            action_desc = "created and started in detached rootless mode" if start else "created"
            return ToolSuccess(
                message=f"Container '{details.name}' {action_desc}.",
                data=CreateContainerData(
                    id=details.id,
                    short_id=details.short_id,
                    name=details.name,
                    image=details.image,
                    state=details.state.value,
                    started=start,
                ),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="inspect_container",
        description=(
            "Inspect detailed metadata for a local container by exact name or ID, "
            "with sensitive values redacted."
        ),
    )
    async def inspect_container(
        container: str,
    ) -> ToolSuccess[ContainerDetailsSchema] | ToolError:
        async def _op() -> ToolSuccess[ContainerDetailsSchema]:
            details = await deps.inspect_container.execute(container)
            return ToolSuccess(
                message=f"Inspected container '{details.name}'.",
                data=ContainerDetailsSchema.from_domain(details),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="start_container",
        description="Start a created or stopped local container by exact name or ID.",
    )
    async def start_container(
        container: str,
    ) -> ToolSuccess[ContainerStateChangeData] | ToolError:
        async def _op() -> ToolSuccess[ContainerStateChangeData]:
            details = await deps.start_container.execute(container)
            return ToolSuccess(
                message=f"Container '{details.name}' started.",
                data=ContainerStateChangeData(
                    id=details.id, name=details.name, state=details.state.value
                ),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="stop_container",
        description=(
            "Stop a running local container by exact name or ID. Requires explicit confirm=true."
        ),
    )
    async def stop_container(
        container: str,
        confirm: bool = False,
        timeout_seconds: int | None = None,
    ) -> ToolSuccess[ContainerStateChangeData] | ToolError:
        async def _op() -> ToolSuccess[ContainerStateChangeData]:
            details = await deps.stop_container.execute(
                container, confirm=confirm, timeout_seconds=timeout_seconds
            )
            return ToolSuccess(
                message=f"Container '{details.name}' stopped.",
                data=ContainerStateChangeData(
                    id=details.id, name=details.name, state=details.state.value
                ),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="restart_container",
        description="Restart a local container by exact name or ID.",
    )
    async def restart_container(
        container: str,
        timeout_seconds: int | None = None,
    ) -> ToolSuccess[ContainerStateChangeData] | ToolError:
        async def _op() -> ToolSuccess[ContainerStateChangeData]:
            details = await deps.restart_container.execute(
                container, timeout_seconds=timeout_seconds
            )
            return ToolSuccess(
                message=f"Container '{details.name}' restarted.",
                data=ContainerStateChangeData(
                    id=details.id, name=details.name, state=details.state.value
                ),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="remove_container",
        description=(
            "Remove a stopped or created local container by exact name or ID. "
            "Never forces deletion of a running container. Requires explicit confirm=true."
        ),
    )
    async def remove_container(
        container: str,
        confirm: bool = False,
    ) -> ToolSuccess[RemoveContainerData] | ToolError:
        async def _op() -> ToolSuccess[RemoveContainerData]:
            removed = await deps.remove_container.execute(container, confirm=confirm)
            return ToolSuccess(
                message=f"Container '{removed.name}' removed.",
                data=RemoveContainerData(id=removed.id, name=removed.name, removed=True),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="get_container_logs",
        description=(
            "Retrieve recent redacted logs from a local container by exact name or ID, "
            "bounded by line count and byte cap."
        ),
    )
    async def get_container_logs(
        container: str,
        tail: int = 100,
        stdout: bool = True,
        stderr: bool = True,
        timestamps: bool = False,
    ) -> ToolSuccess[ContainerLogsData] | ToolError:
        async def _op() -> ToolSuccess[ContainerLogsData]:
            result = await deps.get_container_logs.execute(
                container,
                tail=tail,
                stdout=stdout,
                stderr=stderr,
                timestamps=timestamps,
            )
            return ToolSuccess(
                message=(
                    f"Retrieved {result.returned_lines} log line(s) from container "
                    f"'{result.container}'."
                ),
                data=ContainerLogsData(
                    container=result.container,
                    lines=list(result.lines),
                    returned_lines=result.returned_lines,
                    returned_bytes=result.returned_bytes,
                    truncated=result.truncated,
                    truncation_reason=result.truncation_reason,
                ),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="exec_container_command",
        description=(
            "Execute a non-interactive command inside a running local container using an "
            "explicit executable and argument list (no shell interpolation), returning exit "
            "status and bounded, redacted output."
        ),
    )
    async def exec_container_command(
        container: str,
        command: list[str],
        env: dict[str, str] | None = None,
        workdir: str | None = None,
        timeout_seconds: int | None = None,
    ) -> ToolSuccess[ExecCommandData] | ToolError:
        async def _op() -> ToolSuccess[ExecCommandData]:
            result = await deps.exec_container_command.execute(
                container,
                command=command,
                env=env,
                workdir=workdir,
                timeout_seconds=timeout_seconds,
            )
            return ToolSuccess(
                message=(
                    f"Command completed inside container '{result.container}' "
                    f"with exit code {result.exit_code}."
                ),
                data=ExecCommandData(
                    container=result.container,
                    command=list(result.command),
                    exit_code=result.exit_code,
                    stdout=result.stdout,
                    stderr=result.stderr,
                    truncated=result.truncated,
                ),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)
