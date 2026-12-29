from __future__ import annotations

from podman_mcp.domain.exceptions import ConfirmationRequiredError
from podman_mcp.domain.ports.network_port import NetworkPort
from podman_mcp.domain.value_objects.identifiers import NetworkIdOrName


class RemoveNetworkUseCase:
    def __init__(self, port: NetworkPort) -> None:
        self._port = port

    async def execute(self, network: str, *, confirm: bool = False) -> str:
        target = NetworkIdOrName(network)
        if confirm is not True:
            raise ConfirmationRequiredError(
                f"Removing network '{target.value}' requires explicit confirmation (confirm=true)."
            )
        await self._port.remove_network(target.value)
        return target.value
