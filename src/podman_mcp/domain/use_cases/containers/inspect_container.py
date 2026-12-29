from __future__ import annotations

from dataclasses import replace

from podman_mcp.domain.entities.container import ContainerDetails
from podman_mcp.domain.ports.container_port import ContainerPort
from podman_mcp.domain.services.redactor import SecretRedactor
from podman_mcp.domain.value_objects.identifiers import ContainerIdOrName


class InspectContainerUseCase:
    def __init__(self, port: ContainerPort, redactor: SecretRedactor) -> None:
        self._port = port
        self._redactor = redactor

    async def execute(self, container: str) -> ContainerDetails:
        target = ContainerIdOrName(container)
        details = await self._port.inspect_container(target.value)
        return replace(
            details,
            env=self._redactor.redact_mapping(details.env),
            labels=self._redactor.redact_mapping(details.labels),
            command=self._redactor.redact_command(details.command),
        )
