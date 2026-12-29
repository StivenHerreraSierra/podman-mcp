from __future__ import annotations

from podman_mcp.domain.entities.container import ContainerSummary
from podman_mcp.domain.entities.pagination import Page
from podman_mcp.domain.ports.container_port import ContainerPort
from podman_mcp.domain.services.pagination import PaginationService


class ListContainersUseCase:
    def __init__(self, port: ContainerPort, pagination: PaginationService) -> None:
        self._port = port
        self._pagination = pagination

    async def execute(
        self,
        *,
        all_containers: bool = True,
        limit: int | None = None,
        offset: int = 0,
    ) -> Page[ContainerSummary]:
        request = self._pagination.create_request(limit=limit, offset=offset)
        containers = await self._port.list_containers(all_containers=all_containers)
        ordered = sorted(containers, key=lambda item: (item.created_at, item.name), reverse=True)
        return self._pagination.paginate(ordered, request)
