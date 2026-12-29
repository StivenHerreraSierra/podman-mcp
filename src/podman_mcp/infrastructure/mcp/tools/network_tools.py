from __future__ import annotations

import logging
from dataclasses import dataclass

from mcp.server.mcpserver import MCPServer

from podman_mcp.domain.services.redactor import SecretRedactor
from podman_mcp.domain.use_cases.networks.create_network import CreateNetworkUseCase
from podman_mcp.domain.use_cases.networks.inspect_network import InspectNetworkUseCase
from podman_mcp.domain.use_cases.networks.list_networks import ListNetworksUseCase
from podman_mcp.domain.use_cases.networks.remove_network import RemoveNetworkUseCase
from podman_mcp.infrastructure.mcp.error_handler import run_with_error_boundary
from podman_mcp.infrastructure.mcp.schemas.common import ToolError, ToolSuccess
from podman_mcp.infrastructure.mcp.schemas.networks import (
    CreateNetworkData,
    ListNetworksData,
    NetworkDetailsSchema,
    RemoveNetworkData,
)


@dataclass(frozen=True, slots=True)
class NetworkToolDeps:
    list_networks: ListNetworksUseCase
    inspect_network: InspectNetworkUseCase
    create_network: CreateNetworkUseCase
    remove_network: RemoveNetworkUseCase


def register_network_tools(
    server: MCPServer,
    deps: NetworkToolDeps,
    *,
    redactor: SecretRedactor,
    logger: logging.Logger | None = None,
) -> None:
    """Register all 4 network management MCP tools on the given MCPServer instance."""

    @server.tool(
        name="list_networks",
        description="List local Podman networks with bounded pagination.",
    )
    async def list_networks(
        limit: int | None = None,
        offset: int = 0,
    ) -> ToolSuccess[ListNetworksData] | ToolError:
        async def _op() -> ToolSuccess[ListNetworksData]:
            page = await deps.list_networks.execute(limit=limit, offset=offset)
            return ToolSuccess(
                message=f"Returned {page.returned} of {page.total} local networks.",
                data=ListNetworksData.from_page(page),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="inspect_network",
        description="Inspect detailed metadata for a local network by exact name or ID.",
    )
    async def inspect_network(
        network: str,
    ) -> ToolSuccess[NetworkDetailsSchema] | ToolError:
        async def _op() -> ToolSuccess[NetworkDetailsSchema]:
            details = await deps.inspect_network.execute(network)
            return ToolSuccess(
                message=f"Inspected network '{details.name}'.",
                data=NetworkDetailsSchema.from_domain(details),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="create_network",
        description="Create a new local Podman network. Fails if the name already exists.",
    )
    async def create_network(
        name: str,
        internal: bool = False,
        labels: dict[str, str] | None = None,
    ) -> ToolSuccess[CreateNetworkData] | ToolError:
        async def _op() -> ToolSuccess[CreateNetworkData]:
            details = await deps.create_network.execute(name, internal=internal, labels=labels)
            return ToolSuccess(
                message=f"Network '{details.name}' created.",
                data=CreateNetworkData(
                    id=details.id,
                    name=details.name,
                    driver=details.driver,
                    internal=details.internal,
                ),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="remove_network",
        description=(
            "Remove an unused local network by exact name or ID. Refuses deletion if "
            "attached to any container. Requires explicit confirm=true."
        ),
    )
    async def remove_network(
        network: str,
        confirm: bool = False,
    ) -> ToolSuccess[RemoveNetworkData] | ToolError:
        async def _op() -> ToolSuccess[RemoveNetworkData]:
            removed = await deps.remove_network.execute(network, confirm=confirm)
            return ToolSuccess(
                message=f"Network '{removed}' removed.",
                data=RemoveNetworkData(network=removed, removed=True),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)
