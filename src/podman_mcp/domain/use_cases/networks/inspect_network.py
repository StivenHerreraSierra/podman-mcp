from __future__ import annotations

from dataclasses import replace

from podman_mcp.domain.entities.network import NetworkDetails
from podman_mcp.domain.ports.network_port import NetworkPort
from podman_mcp.domain.services.redactor import SecretRedactor
from podman_mcp.domain.value_objects.identifiers import NetworkIdOrName


class InspectNetworkUseCase:
    def __init__(self, port: NetworkPort, redactor: SecretRedactor) -> None:
        self._port = port
        self._redactor = redactor

    async def execute(self, network: str) -> NetworkDetails:
        target = NetworkIdOrName(network)
        details = await self._port.inspect_network(target.value)
        return replace(
            details,
            labels=self._redactor.redact_mapping(details.labels, sanitize_paths=True),
            options=self._redactor.redact_mapping(details.options, sanitize_paths=True),
        )
