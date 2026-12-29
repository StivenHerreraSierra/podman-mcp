from __future__ import annotations

from urllib.parse import quote

from podman_mcp.domain.entities.volume import VolumeDetails, VolumeSummary
from podman_mcp.domain.exceptions import PodmanRuntimeError, ResourceInUseError
from podman_mcp.domain.value_objects.container_config import LabelMap
from podman_mcp.domain.value_objects.identifiers import VolumeName
from podman_mcp.infrastructure.podman.client import PodmanSocketClient
from podman_mcp.infrastructure.podman.exceptions import translate_podman_http_error
from podman_mcp.infrastructure.podman.mappers import map_volume_details, map_volume_summary


def _quote_id(identifier: str) -> str:
    return quote(identifier, safe="")


class PodmanVolumeAdapter:
    """Driven adapter implementing VolumePort against Libpod REST API v5."""

    def __init__(self, client: PodmanSocketClient) -> None:
        self._client = client

    async def list_volumes(self) -> list[VolumeSummary]:
        response = await self._client.request(
            "GET",
            "/volumes/json",
            timeout_category="default",
            resource="volumes",
            action="list volumes",
        )
        raw_items = response.json()
        if not isinstance(raw_items, list):
            raise PodmanRuntimeError("Podman returned an unexpected volume list format.")
        return [map_volume_summary(item) for item in raw_items if isinstance(item, dict)]

    async def volume_exists(self, name: str) -> bool:
        response = await self._client.request(
            "GET",
            f"/volumes/{_quote_id(name)}/exists",
            timeout_category="default",
            resource=f"volume '{name}'",
            action="check volume existence",
            raise_for_status=False,
        )
        if response.status_code == 204:
            return True
        if response.status_code == 404:
            return False
        raise translate_podman_http_error(
            response.status_code,
            response.content,
            resource=f"volume '{name}'",
            action="check volume existence",
        )

    async def inspect_volume(self, name: str) -> VolumeDetails:
        response = await self._client.request(
            "GET",
            f"/volumes/{_quote_id(name)}/json",
            timeout_category="default",
            resource=f"volume '{name}'",
            action="inspect volume",
        )
        data = response.json()
        if not isinstance(data, dict):
            raise PodmanRuntimeError("Podman returned an unexpected volume inspect format.")
        return map_volume_details(data)

    async def create_volume(
        self,
        name: VolumeName,
        *,
        labels: LabelMap | None = None,
    ) -> VolumeDetails:
        body: dict[str, object] = {"Name": name.value}
        if labels is not None:
            body["Labels"] = labels.as_dict()
        response = await self._client.request(
            "POST",
            "/volumes/create",
            json_body=body,
            timeout_category="default",
            resource=f"volume '{name.value}'",
            action="create volume",
        )
        data = response.json()
        if not isinstance(data, dict):
            raise PodmanRuntimeError("Podman returned an unexpected volume create format.")
        return map_volume_details(data)

    async def remove_volume(self, name: str) -> None:
        response = await self._client.request(
            "DELETE",
            f"/volumes/{_quote_id(name)}",
            params={"force": "false"},
            timeout_category="default",
            resource=f"volume '{name}'",
            action="remove volume",
            raise_for_status=False,
        )
        if response.status_code == 409:
            raise ResourceInUseError(
                f"Cannot remove volume '{name}': it is currently mounted by a container."
            )
        if response.status_code >= 300:
            raise translate_podman_http_error(
                response.status_code,
                response.content,
                resource=f"volume '{name}'",
                action="remove volume",
            )
