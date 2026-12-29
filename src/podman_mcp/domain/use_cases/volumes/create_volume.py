from __future__ import annotations

from collections.abc import Mapping

from podman_mcp.domain.entities.volume import VolumeDetails
from podman_mcp.domain.exceptions import ResourceConflictError
from podman_mcp.domain.ports.volume_port import VolumePort
from podman_mcp.domain.value_objects.container_config import LabelMap
from podman_mcp.domain.value_objects.identifiers import VolumeName


class CreateVolumeUseCase:
    def __init__(self, port: VolumePort) -> None:
        self._port = port

    async def execute(
        self,
        name: str,
        *,
        labels: Mapping[str, str] | None = None,
    ) -> VolumeDetails:
        validated_name = VolumeName(name)
        validated_labels = LabelMap.from_mapping(labels) if labels else None
        if await self._port.volume_exists(validated_name.value):
            raise ResourceConflictError(f"Volume '{validated_name.value}' already exists locally.")
        return await self._port.create_volume(validated_name, labels=validated_labels)
