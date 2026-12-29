from __future__ import annotations

from podman_mcp.domain.exceptions import ConfirmationRequiredError
from podman_mcp.domain.ports.volume_port import VolumePort
from podman_mcp.domain.value_objects.identifiers import VolumeName


class RemoveVolumeUseCase:
    def __init__(self, port: VolumePort) -> None:
        self._port = port

    async def execute(self, name: str, *, confirm: bool = False) -> str:
        target = VolumeName(name)
        if confirm is not True:
            raise ConfirmationRequiredError(
                f"Removing volume '{target.value}' requires explicit confirmation (confirm=true)."
            )
        await self._port.remove_volume(target.value)
        return target.value
