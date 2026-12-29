from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from podman_mcp.domain.entities.image import (
    BuildImageResult,
    ImageDetails,
    ImageSummary,
    PullImageResult,
)
from podman_mcp.domain.exceptions import (
    BuildFailedError,
    DomainError,
    ResourceConflictError,
    ResourceInUseError,
    ResourceNotFoundError,
)
from podman_mcp.domain.ports.progress import ProgressReporter
from podman_mcp.domain.value_objects.images import ImageBuildTag, InlineDockerfile


class FakeImagePort:
    """In-memory fake implementing ImagePort for isolated async unit tests."""

    def __init__(
        self,
        *,
        images: list[ImageDetails] | None = None,
        in_use_images: set[str] | None = None,
        error: Exception | None = None,
        build_error: BuildFailedError | None = None,
        delay_seconds: float = 0.0,
    ) -> None:
        self.images: dict[str, ImageDetails] = {}
        for img in images or []:
            self.images[img.id] = img
        self.in_use_images: set[str] = set(in_use_images or set())
        self.error = error
        self.build_error = build_error
        self.delay_seconds = delay_seconds
        self._counter = len(self.images)

    def _raise_if_fault(self) -> None:
        if self.error is not None:
            raise self.error

    def _find(self, identifier: str) -> ImageDetails:
        for img in self.images.values():
            if img.id == identifier or img.short_id == identifier or identifier in img.repo_tags:
                return img
        raise ResourceNotFoundError(f"Image '{identifier}' does not exist locally.")

    async def list_images(self) -> list[ImageSummary]:
        self._raise_if_fault()
        return [
            ImageSummary(
                id=img.id,
                short_id=img.short_id,
                repo_tags=img.repo_tags,
                size_bytes=img.size_bytes,
                created_at=img.created_at,
            )
            for img in self.images.values()
        ]

    async def image_exists(self, reference: str) -> bool:
        self._raise_if_fault()
        try:
            self._find(reference)
            return True
        except ResourceNotFoundError:
            return False

    async def inspect_image(self, identifier: str) -> ImageDetails:
        self._raise_if_fault()
        return self._find(identifier)

    async def pull_image(
        self,
        reference: str,
        *,
        normalized_reference: str,
        progress: ProgressReporter | None = None,
    ) -> PullImageResult:
        self._raise_if_fault()
        if progress is not None:
            await progress.report(1.0, 2.0, f"Pulling {normalized_reference}")
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)
        self._counter += 1
        img_id = f"sha256:{self._counter:064x}"
        short_id = f"{self._counter:064x}"[:12]
        details = ImageDetails(
            id=img_id,
            short_id=short_id,
            repo_tags=(reference, normalized_reference),
            repo_digests=(),
            size_bytes=1024,
            created_at=datetime.now(UTC),
            architecture="amd64",
            os="linux",
            entrypoint=(),
            cmd=(),
            exposed_ports=(),
            env={},
            labels={},
        )
        self.images[img_id] = details
        if progress is not None:
            await progress.report(2.0, 2.0, f"Pulled {normalized_reference}")
        return PullImageResult(
            id=img_id,
            short_id=short_id,
            reference=reference,
            normalized_reference=normalized_reference,
        )

    async def build_image(
        self,
        tag: ImageBuildTag,
        dockerfile: InlineDockerfile,
        *,
        no_cache: bool = False,
        progress: ProgressReporter | None = None,
    ) -> BuildImageResult:
        self._raise_if_fault()
        if progress is not None:
            await progress.report(1.0, 2.0, f"Building {tag.value}")
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)
        if self.build_error is not None:
            raise self.build_error
        if await self.image_exists(tag.value):
            raise ResourceConflictError(f"Image '{tag.value}' already exists locally.")
        self._counter += 1
        img_id = f"sha256:{self._counter:064x}"
        short_id = f"{self._counter:064x}"[:12]
        details = ImageDetails(
            id=img_id,
            short_id=short_id,
            repo_tags=(tag.value,),
            repo_digests=(),
            size_bytes=2048,
            created_at=datetime.now(UTC),
            architecture="amd64",
            os="linux",
            entrypoint=(),
            cmd=(),
            exposed_ports=(),
            env={},
            labels={},
        )
        self.images[img_id] = details
        if progress is not None:
            await progress.report(2.0, 2.0, f"Built {tag.value}")
        return BuildImageResult(
            id=img_id,
            short_id=short_id,
            name=tag.name,
            tag=tag.tag,
            reference=tag.value,
        )

    async def remove_image(self, identifier: str) -> None:
        self._raise_if_fault()
        img = self._find(identifier)
        if (
            identifier in self.in_use_images
            or img.id in self.in_use_images
            or any(t in self.in_use_images for t in img.repo_tags)
        ):
            raise ResourceInUseError(f"Image '{identifier}' is currently in use by a container.")
        del self.images[img.id]

    def set_error(self, error: DomainError | None) -> None:
        self.error = error
