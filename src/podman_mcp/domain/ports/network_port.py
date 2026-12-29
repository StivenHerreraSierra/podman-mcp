from __future__ import annotations

from typing import Protocol

from podman_mcp.domain.entities.network import NetworkDetails, NetworkSummary
from podman_mcp.domain.value_objects.container_config import LabelMap
from podman_mcp.domain.value_objects.identifiers import NetworkName


class NetworkPort(Protocol):
    """Driven port for local rootless Podman network operations."""

    async def list_networks(self) -> list[NetworkSummary]: ...

    async def network_exists(self, identifier: str) -> bool: ...

    async def inspect_network(self, identifier: str) -> NetworkDetails: ...

    async def create_network(
        self,
        name: NetworkName,
        *,
        internal: bool = False,
        labels: LabelMap | None = None,
    ) -> NetworkDetails: ...

    async def remove_network(self, identifier: str) -> None: ...
