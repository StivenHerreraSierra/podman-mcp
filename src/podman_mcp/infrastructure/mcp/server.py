from __future__ import annotations

import logging

from mcp.server.mcpserver import MCPServer

from podman_mcp.domain.services.redactor import SecretRedactor
from podman_mcp.infrastructure.mcp.tools.container_tools import (
    ContainerToolDeps,
    register_container_tools,
)
from podman_mcp.infrastructure.mcp.tools.image_tools import (
    ImageToolDeps,
    register_image_tools,
)
from podman_mcp.infrastructure.mcp.tools.network_tools import (
    NetworkToolDeps,
    register_network_tools,
)
from podman_mcp.infrastructure.mcp.tools.volume_tools import (
    VolumeToolDeps,
    register_volume_tools,
)

__all__ = [
    "ContainerToolDeps",
    "ImageToolDeps",
    "NetworkToolDeps",
    "VolumeToolDeps",
    "create_mcp_server",
]


def create_mcp_server(
    *,
    container_deps: ContainerToolDeps,
    image_deps: ImageToolDeps | None = None,
    volume_deps: VolumeToolDeps | None = None,
    network_deps: NetworkToolDeps | None = None,
    redactor: SecretRedactor | None = None,
    logger: logging.Logger | None = None,
) -> MCPServer:
    """Create and configure the Podman MCP Server instance with all 22 tools."""
    resolved_redactor = redactor or SecretRedactor()
    server = MCPServer(
        name="podman-mcp",
        instructions=(
            "Local rootless Podman MCP server providing typed, validated tools for "
            "containers, images, volumes, and networks."
        ),
    )
    register_container_tools(server, container_deps, redactor=resolved_redactor, logger=logger)
    if image_deps is not None:
        register_image_tools(server, image_deps, redactor=resolved_redactor, logger=logger)
    if volume_deps is not None:
        register_volume_tools(server, volume_deps, redactor=resolved_redactor, logger=logger)
    if network_deps is not None:
        register_network_tools(server, network_deps, redactor=resolved_redactor, logger=logger)
    return server
