from __future__ import annotations

from datetime import UTC, datetime

from podman_mcp.domain.entities.network import NetworkDetails, NetworkSubnet, NetworkSummary
from podman_mcp.domain.exceptions import (
    DomainError,
    ResourceConflictError,
    ResourceInUseError,
    ResourceNotFoundError,
)
from podman_mcp.domain.value_objects.container_config import LabelMap
from podman_mcp.domain.value_objects.identifiers import NetworkName


class FakeNetworkPort:
    """In-memory fake implementing NetworkPort for isolated async unit tests."""

    def __init__(
        self,
        *,
        networks: list[NetworkDetails] | None = None,
        in_use_networks: set[str] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.networks: dict[str, NetworkDetails] = {n.name: n for n in (networks or [])}
        self.in_use_networks: set[str] = set(in_use_networks or set())
        self.error = error
        self._counter = len(self.networks)

    def _raise_if_fault(self) -> None:
        if self.error is not None:
            raise self.error

    def _find(self, identifier: str) -> NetworkDetails:
        if identifier in self.networks:
            return self.networks[identifier]
        for net in self.networks.values():
            if net.id == identifier or net.id.startswith(identifier):
                return net
        raise ResourceNotFoundError(f"Network '{identifier}' does not exist locally.")

    async def list_networks(self) -> list[NetworkSummary]:
        self._raise_if_fault()
        return [
            NetworkSummary(
                id=n.id,
                name=n.name,
                driver=n.driver,
                subnets=n.subnets,
                internal=n.internal,
                dns_enabled=n.dns_enabled,
                created_at=n.created_at,
            )
            for n in self.networks.values()
        ]

    async def network_exists(self, identifier: str) -> bool:
        self._raise_if_fault()
        try:
            self._find(identifier)
            return True
        except ResourceNotFoundError:
            return False

    async def inspect_network(self, identifier: str) -> NetworkDetails:
        self._raise_if_fault()
        return self._find(identifier)

    async def create_network(
        self,
        name: NetworkName,
        *,
        internal: bool = False,
        labels: LabelMap | None = None,
    ) -> NetworkDetails:
        self._raise_if_fault()
        if name.value in self.networks:
            raise ResourceConflictError(f"Network '{name.value}' already exists locally.")
        self._counter += 1
        details = NetworkDetails(
            id=f"{self._counter:064x}",
            name=name.value,
            driver="bridge",
            subnets=(NetworkSubnet(subnet="10.89.0.0/24", gateway="10.89.0.1"),),
            internal=internal,
            dns_enabled=True,
            created_at=datetime.now(UTC),
            labels=labels.as_dict() if labels is not None else {},
            options={},
            ipv6_enabled=False,
        )
        self.networks[details.name] = details
        return details

    async def remove_network(self, identifier: str) -> None:
        self._raise_if_fault()
        net = self._find(identifier)
        if net.name in self.in_use_networks or net.id in self.in_use_networks:
            raise ResourceInUseError(f"Network '{net.name}' is currently attached to a container.")
        del self.networks[net.name]

    def set_error(self, error: DomainError | None) -> None:
        self.error = error
