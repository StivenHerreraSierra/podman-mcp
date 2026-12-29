from __future__ import annotations

from dataclasses import replace

from podman_mcp.domain.entities.image import ImageDetails
from podman_mcp.domain.ports.image_port import ImagePort
from podman_mcp.domain.services.redactor import SecretRedactor
from podman_mcp.domain.value_objects.images import ImageIdOrReference


class InspectImageUseCase:
    def __init__(self, port: ImagePort, redactor: SecretRedactor) -> None:
        self._port = port
        self._redactor = redactor

    async def execute(self, image: str) -> ImageDetails:
        target = ImageIdOrReference(image)
        details = await self._port.inspect_image(target.value)
        return replace(
            details,
            env=self._redactor.redact_mapping(details.env),
            labels=self._redactor.redact_mapping(details.labels),
            entrypoint=self._redactor.redact_command(details.entrypoint),
            cmd=self._redactor.redact_command(details.cmd),
        )
