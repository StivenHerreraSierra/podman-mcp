from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from podman_mcp.domain.entities.container import (
    ContainerCreateSpec,
    ContainerDetails,
    ContainerLogResult,
    ContainerSummary,
    ExecResult,
)
from podman_mcp.domain.value_objects.container_config import CommandArgs, ContainerPath


class ContainerPort(Protocol):
    """Driven port for local rootless Podman container operations."""

    async def list_containers(self, *, all_containers: bool = True) -> list[ContainerSummary]: ...

    async def image_exists(self, reference: str) -> bool: ...

    async def create_container(self, spec: ContainerCreateSpec) -> ContainerDetails: ...

    async def inspect_container(self, identifier: str) -> ContainerDetails: ...

    async def start_container(self, identifier: str) -> ContainerDetails: ...

    async def stop_container(
        self, identifier: str, *, timeout_seconds: int = 10
    ) -> ContainerDetails: ...

    async def restart_container(
        self, identifier: str, *, timeout_seconds: int = 10
    ) -> ContainerDetails: ...

    async def remove_container(self, identifier: str) -> None: ...

    async def get_logs(
        self,
        identifier: str,
        *,
        tail: int = 100,
        stdout: bool = True,
        stderr: bool = True,
        timestamps: bool = False,
        max_bytes: int = 65_536,
    ) -> ContainerLogResult: ...

    async def exec_command(
        self,
        identifier: str,
        *,
        command: CommandArgs,
        env: Mapping[str, str] | None = None,
        workdir: ContainerPath | None = None,
        timeout_seconds: float = 30.0,
        max_output_bytes: int = 65_536,
    ) -> ExecResult: ...
