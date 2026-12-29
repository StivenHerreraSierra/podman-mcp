from __future__ import annotations

from podman_mcp.domain.entities.pagination import Page
from podman_mcp.domain.entities.volume import VolumeSummary
from podman_mcp.domain.ports.volume_port import VolumePort
from podman_mcp.domain.services.pagination import PaginationService


class ListVolumesUseCase:
    def __init__(self, port: VolumePort, pagination: PaginationService) -> None:
        self._port = port
        self._pagination = pagination

    async def execute(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> Page[VolumeSummary]:
        request = self._pagination.create_request(limit=limit, offset=offset)
        volumes = await self._port.list_volumes()
        ordered = sorted(volumes, key=lambda v: v.name)
        return self._pagination.paginate(ordered, request)
