from __future__ import annotations

import logging
from dataclasses import dataclass

from mcp.server.mcpserver import MCPServer

from podman_mcp.domain.services.redactor import SecretRedactor
from podman_mcp.domain.use_cases.volumes.create_volume import CreateVolumeUseCase
from podman_mcp.domain.use_cases.volumes.inspect_volume import InspectVolumeUseCase
from podman_mcp.domain.use_cases.volumes.list_volumes import ListVolumesUseCase
from podman_mcp.domain.use_cases.volumes.remove_volume import RemoveVolumeUseCase
from podman_mcp.infrastructure.mcp.error_handler import run_with_error_boundary
from podman_mcp.infrastructure.mcp.schemas.common import ToolError, ToolSuccess
from podman_mcp.infrastructure.mcp.schemas.volumes import (
    CreateVolumeData,
    ListVolumesData,
    RemoveVolumeData,
    VolumeDetailsSchema,
)


@dataclass(frozen=True, slots=True)
class VolumeToolDeps:
    list_volumes: ListVolumesUseCase
    inspect_volume: InspectVolumeUseCase
    create_volume: CreateVolumeUseCase
    remove_volume: RemoveVolumeUseCase


def register_volume_tools(
    server: MCPServer,
    deps: VolumeToolDeps,
    *,
    redactor: SecretRedactor,
    logger: logging.Logger | None = None,
) -> None:
    """Register all 4 volume management MCP tools on the given MCPServer instance."""

    @server.tool(
        name="list_volumes",
        description="List local Podman volumes with bounded pagination.",
    )
    async def list_volumes(
        limit: int | None = None,
        offset: int = 0,
    ) -> ToolSuccess[ListVolumesData] | ToolError:
        async def _op() -> ToolSuccess[ListVolumesData]:
            page = await deps.list_volumes.execute(limit=limit, offset=offset)
            return ToolSuccess(
                message=f"Returned {page.returned} of {page.total} local volumes.",
                data=ListVolumesData.from_page(page),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="inspect_volume",
        description=(
            "Inspect metadata for a local volume by exact name (redacted, without exposing "
            "raw host filesystem paths)."
        ),
    )
    async def inspect_volume(
        name: str,
    ) -> ToolSuccess[VolumeDetailsSchema] | ToolError:
        async def _op() -> ToolSuccess[VolumeDetailsSchema]:
            details = await deps.inspect_volume.execute(name)
            return ToolSuccess(
                message=f"Inspected volume '{details.name}'.",
                data=VolumeDetailsSchema.from_domain(details),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="create_volume",
        description="Create a new local named Podman volume. Fails if the name already exists.",
    )
    async def create_volume(
        name: str,
        labels: dict[str, str] | None = None,
    ) -> ToolSuccess[CreateVolumeData] | ToolError:
        async def _op() -> ToolSuccess[CreateVolumeData]:
            details = await deps.create_volume.execute(name, labels=labels)
            return ToolSuccess(
                message=f"Volume '{details.name}' created.",
                data=CreateVolumeData(
                    name=details.name,
                    driver=details.driver,
                    created_at=details.created_at.isoformat() if details.created_at else None,
                ),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="remove_volume",
        description=(
            "Remove an unused local volume by exact name. Refuses deletion if mounted by "
            "any container. Requires explicit confirm=true."
        ),
    )
    async def remove_volume(
        name: str,
        confirm: bool = False,
    ) -> ToolSuccess[RemoveVolumeData] | ToolError:
        async def _op() -> ToolSuccess[RemoveVolumeData]:
            removed = await deps.remove_volume.execute(name, confirm=confirm)
            return ToolSuccess(
                message=f"Volume '{removed}' removed.",
                data=RemoveVolumeData(name=removed, removed=True),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)
