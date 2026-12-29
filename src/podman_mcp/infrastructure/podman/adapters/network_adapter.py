from __future__ import annotations

from urllib.parse import quote

from podman_mcp.domain.entities.network import NetworkDetails, NetworkSummary
from podman_mcp.domain.exceptions import PodmanRuntimeError, ResourceInUseError
from podman_mcp.domain.value_objects.container_config import LabelMap
from podman_mcp.domain.value_objects.identifiers import NetworkName
from podman_mcp.infrastructure.podman.client import PodmanSocketClient
from podman_mcp.infrastructure.podman.exceptions import translate_podman_http_error
from podman_mcp.infrastructure.podman.mappers import map_network_details, map_network_summary


def _quote_id(identifier: str) -> str:
    return quote(identifier, safe="")


class PodmanNetworkAdapter:
    """Driven adapter implementing NetworkPort against Libpod REST API v5."""

    def __init__(self, client: PodmanSocketClient) -> None:
        self._client = client

    async def list_networks(self) -> list[NetworkSummary]:
        response = await self._client.request(
            "GET",
            "/networks/json",
            timeout_category="default",
            resource="networks",
            action="list networks",
        )
        raw_items = response.json()
        if not isinstance(raw_items, list):
            raise PodmanRuntimeError("Podman returned an unexpected network list format.")
        return [map_network_summary(item) for item in raw_items if isinstance(item, dict)]

    async def network_exists(self, identifier: str) -> bool:
        response = await self._client.request(
            "GET",
            f"/networks/{_quote_id(identifier)}/exists",
            timeout_category="default",
            resource=f"network '{identifier}'",
            action="check network existence",
            raise_for_status=False,
        )
        if response.status_code == 204:
            return True
        if response.status_code == 404:
            return False
        raise translate_podman_http_error(
            response.status_code,
            response.content,
            resource=f"network '{identifier}'",
            action="check network existence",
        )

    async def inspect_network(self, identifier: str) -> NetworkDetails:
        response = await self._client.request(
            "GET",
            f"/networks/{_quote_id(identifier)}/json",
            timeout_category="default",
            resource=f"network '{identifier}'",
            action="inspect network",
        )
        data = response.json()
        if not isinstance(data, dict):
            raise PodmanRuntimeError("Podman returned an unexpected network inspect format.")
        return map_network_details(data)

    async def create_network(
        self,
        name: NetworkName,
        *,
        internal: bool = False,
        labels: LabelMap | None = None,
    ) -> NetworkDetails:
        body: dict[str, object] = {"name": name.value, "internal": internal}
        if labels is not None:
            body["labels"] = labels.as_dict()
        response = await self._client.request(
            "POST",
            "/networks/create",
            json_body=body,
            timeout_category="default",
            resource=f"network '{name.value}'",
            action="create network",
        )
        data = response.json()
        if not isinstance(data, dict):
            raise PodmanRuntimeError("Podman returned an unexpected network create format.")
        return map_network_details(data)

    async def remove_network(self, identifier: str) -> None:
        response = await self._client.request(
            "DELETE",
            f"/networks/{_quote_id(identifier)}",
            params={"force": "false"},
            timeout_category="default",
            resource=f"network '{identifier}'",
            action="remove network",
            raise_for_status=False,
        )
        if response.status_code == 409:
            raise ResourceInUseError(
                f"Cannot remove network '{identifier}': it is currently attached to a container."
            )
        if response.status_code >= 300:
            raise translate_podman_http_error(
                response.status_code,
                response.content,
                resource=f"network '{identifier}'",
                action="remove network",
            )
