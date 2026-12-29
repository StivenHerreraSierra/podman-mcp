from __future__ import annotations

from typing import Protocol

from podman_mcp.domain.entities.image import (
    BuildImageResult,
    ImageDetails,
    ImageSummary,
    PullImageResult,
)
from podman_mcp.domain.ports.progress import ProgressReporter
from podman_mcp.domain.value_objects.images import ImageBuildTag, InlineDockerfile


class ImagePort(Protocol):
    """Driven port for local rootless Podman image operations."""

    async def list_images(self) -> list[ImageSummary]: ...

    async def image_exists(self, reference: str) -> bool: ...

    async def inspect_image(self, identifier: str) -> ImageDetails: ...

    async def pull_image(
        self,
        reference: str,
        *,
        normalized_reference: str,
        progress: ProgressReporter | None = None,
    ) -> PullImageResult: ...

    async def build_image(
        self,
        tag: ImageBuildTag,
        dockerfile: InlineDockerfile,
        *,
        no_cache: bool = False,
        progress: ProgressReporter | None = None,
    ) -> BuildImageResult: ...

    async def remove_image(self, identifier: str) -> None: ...
