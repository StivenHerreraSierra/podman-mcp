from __future__ import annotations

from podman_mcp.domain.exceptions import ConfirmationRequiredError
from podman_mcp.domain.ports.image_port import ImagePort
from podman_mcp.domain.value_objects.images import ImageIdOrReference


class RemoveImageUseCase:
    def __init__(self, port: ImagePort) -> None:
        self._port = port

    async def execute(self, image: str, *, confirm: bool = False) -> str:
        target = ImageIdOrReference(image)
        if confirm is not True:
            raise ConfirmationRequiredError(
                f"Removing image '{target.value}' requires explicit confirmation (confirm=true)."
            )
        await self._port.remove_image(target.value)
        return target.value
