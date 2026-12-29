from __future__ import annotations

from collections.abc import Mapping

from podman_mcp.domain.entities.network import NetworkDetails
from podman_mcp.domain.exceptions import ResourceConflictError
from podman_mcp.domain.ports.network_port import NetworkPort
from podman_mcp.domain.value_objects.container_config import LabelMap
from podman_mcp.domain.value_objects.identifiers import NetworkName


class CreateNetworkUseCase:
    def __init__(self, port: NetworkPort) -> None:
        self._port = port

    async def execute(
        self,
        name: str,
        *,
        internal: bool = False,
        labels: Mapping[str, str] | None = None,
    ) -> NetworkDetails:
        validated_name = NetworkName(name)
        validated_labels = LabelMap.from_mapping(labels) if labels else None
        if await self._port.network_exists(validated_name.value):
            raise ResourceConflictError(f"Network '{validated_name.value}' already exists locally.")
        return await self._port.create_network(
            validated_name, internal=internal, labels=validated_labels
        )
