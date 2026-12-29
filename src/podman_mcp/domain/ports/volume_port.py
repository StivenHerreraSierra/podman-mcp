from __future__ import annotations

from typing import Protocol

from podman_mcp.domain.entities.volume import VolumeDetails, VolumeSummary
from podman_mcp.domain.value_objects.container_config import LabelMap
from podman_mcp.domain.value_objects.identifiers import VolumeName


class VolumePort(Protocol):
    """Driven port for local rootless Podman volume operations."""

    async def list_volumes(self) -> list[VolumeSummary]: ...

    async def volume_exists(self, name: str) -> bool: ...

    async def inspect_volume(self, name: str) -> VolumeDetails: ...

    async def create_volume(
        self,
        name: VolumeName,
        *,
        labels: LabelMap | None = None,
    ) -> VolumeDetails: ...

    async def remove_volume(self, name: str) -> None: ...
