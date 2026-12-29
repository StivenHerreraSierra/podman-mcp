from __future__ import annotations

import logging
from dataclasses import dataclass

from mcp.server.mcpserver import MCPServer

from podman_mcp.application.config import AppConfig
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
from podman_mcp.infrastructure.podman.adapters.container_adapter import PodmanContainerAdapter
from podman_mcp.infrastructure.podman.adapters.image_adapter import PodmanImageAdapter
from podman_mcp.infrastructure.podman.adapters.network_adapter import PodmanNetworkAdapter
from podman_mcp.infrastructure.podman.adapters.volume_adapter import PodmanVolumeAdapter
from podman_mcp.infrastructure.podman.client import PodmanSocketClient, TimeoutConfig


@dataclass(slots=True)
class ApplicationContainer:
    config: AppConfig
    client: PodmanSocketClient
    server: MCPServer

    async def aclose(self) -> None:
        await self.client.aclose()


def build_application(
    config: AppConfig,
    *,
    logger: logging.Logger | None = None,
) -> ApplicationContainer:
    """Wire all ports, adapters, domain use cases, and the 22-tool MCP server from AppConfig."""
    redactor = SecretRedactor()
    pagination = PaginationService(
        default_page_limit=config.default_page_limit,
        max_page_limit=config.max_page_limit,
    )
    timeouts = TimeoutConfig(
        default=config.default_timeout_seconds,
        exec=config.exec_timeout_seconds,
        pull=config.pull_timeout_seconds,
        build=config.build_timeout_seconds,
    )
    client = PodmanSocketClient(
        config.socket_path,
        api_version=config.api_version,
        timeouts=timeouts,
    )
    container_adapter = PodmanContainerAdapter(client)
    image_adapter = PodmanImageAdapter(client)
    volume_adapter = PodmanVolumeAdapter(client)
    network_adapter = PodmanNetworkAdapter(client)

    container_deps = ContainerToolDeps(
        list_containers=ListContainersUseCase(container_adapter, pagination),
        create_container=CreateContainerUseCase(container_adapter),
        inspect_container=InspectContainerUseCase(container_adapter, redactor),
        start_container=StartContainerUseCase(container_adapter),
        stop_container=StopContainerUseCase(container_adapter),
        restart_container=RestartContainerUseCase(container_adapter),
        remove_container=RemoveContainerUseCase(container_adapter),
        get_container_logs=GetContainerLogsUseCase(
            container_adapter,
            redactor,
            default_log_lines=config.default_log_lines,
            max_log_lines=config.max_log_lines,
            max_log_bytes=config.max_log_bytes,
        ),
        exec_container_command=ExecContainerCommandUseCase(
            container_adapter,
            redactor,
            exec_timeout_seconds=config.exec_timeout_seconds,
            max_exec_timeout_seconds=config.max_exec_timeout_seconds,
            max_exec_output_bytes=config.max_exec_output_bytes,
        ),
    )

    image_deps = ImageToolDeps(
        list_images=ListImagesUseCase(image_adapter, pagination),
        inspect_image=InspectImageUseCase(image_adapter, redactor),
        pull_image=PullImageUseCase(image_adapter),
        build_image=BuildImageUseCase(
            image_adapter,
            redactor,
            max_dockerfile_bytes=config.max_dockerfile_bytes,
        ),
        remove_image=RemoveImageUseCase(image_adapter),
    )

    volume_deps = VolumeToolDeps(
        list_volumes=ListVolumesUseCase(volume_adapter, pagination),
        inspect_volume=InspectVolumeUseCase(volume_adapter, redactor),
        create_volume=CreateVolumeUseCase(volume_adapter),
        remove_volume=RemoveVolumeUseCase(volume_adapter),
    )

    network_deps = NetworkToolDeps(
        list_networks=ListNetworksUseCase(network_adapter, pagination),
        inspect_network=InspectNetworkUseCase(network_adapter, redactor),
        create_network=CreateNetworkUseCase(network_adapter),
        remove_network=RemoveNetworkUseCase(network_adapter),
    )

    server = create_mcp_server(
        container_deps=container_deps,
        image_deps=image_deps,
        volume_deps=volume_deps,
        network_deps=network_deps,
        redactor=redactor,
        logger=logger,
    )
    return ApplicationContainer(config=config, client=client, server=server)
