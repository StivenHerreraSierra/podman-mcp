from __future__ import annotations

from podman_mcp.domain.entities.network import NetworkSummary
from podman_mcp.domain.entities.pagination import Page
from podman_mcp.domain.ports.network_port import NetworkPort
from podman_mcp.domain.services.pagination import PaginationService


class ListNetworksUseCase:
    def __init__(self, port: NetworkPort, pagination: PaginationService) -> None:
        self._port = port
        self._pagination = pagination

    async def execute(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> Page[NetworkSummary]:
        request = self._pagination.create_request(limit=limit, offset=offset)
        networks = await self._port.list_networks()
        ordered = sorted(networks, key=lambda n: n.name)
        return self._pagination.paginate(ordered, request)
