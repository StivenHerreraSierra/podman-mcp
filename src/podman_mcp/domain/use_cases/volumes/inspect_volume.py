from __future__ import annotations

from dataclasses import replace

from podman_mcp.domain.entities.volume import VolumeDetails
from podman_mcp.domain.ports.volume_port import VolumePort
from podman_mcp.domain.services.redactor import SecretRedactor
from podman_mcp.domain.value_objects.identifiers import VolumeName


class InspectVolumeUseCase:
    def __init__(self, port: VolumePort, redactor: SecretRedactor) -> None:
        self._port = port
        self._redactor = redactor

    async def execute(self, name: str) -> VolumeDetails:
        target = VolumeName(name)
        details = await self._port.inspect_volume(target.value)
        return replace(
            details,
            labels=self._redactor.redact_mapping(details.labels, sanitize_paths=True),
            options=self._redactor.redact_mapping(details.options, sanitize_paths=True),
        )
