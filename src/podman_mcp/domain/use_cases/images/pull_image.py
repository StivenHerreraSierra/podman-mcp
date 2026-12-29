from __future__ import annotations

from podman_mcp.domain.entities.image import PullImageResult
from podman_mcp.domain.ports.image_port import ImagePort
from podman_mcp.domain.ports.progress import ProgressReporter
from podman_mcp.domain.value_objects.images import ImageReference


class PullImageUseCase:
    def __init__(self, port: ImagePort) -> None:
        self._port = port

    async def execute(
        self,
        reference: str,
        *,
        progress: ProgressReporter | None = None,
    ) -> PullImageResult:
        validated = ImageReference(reference)
        normalized = validated.normalized()
        return await self._port.pull_image(
            validated.value,
            normalized_reference=normalized,
            progress=progress,
        )
