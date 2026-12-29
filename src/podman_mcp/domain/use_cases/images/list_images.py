from __future__ import annotations

from podman_mcp.domain.entities.image import ImageSummary
from podman_mcp.domain.entities.pagination import Page
from podman_mcp.domain.ports.image_port import ImagePort
from podman_mcp.domain.services.pagination import PaginationService


class ListImagesUseCase:
    def __init__(self, port: ImagePort, pagination: PaginationService) -> None:
        self._port = port
        self._pagination = pagination

    async def execute(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> Page[ImageSummary]:
        request = self._pagination.create_request(limit=limit, offset=offset)
        images = await self._port.list_images()
        ordered = sorted(images, key=lambda img: (img.created_at, img.id), reverse=True)
        return self._pagination.paginate(ordered, request)
