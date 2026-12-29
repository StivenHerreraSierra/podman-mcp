from __future__ import annotations

from datetime import UTC, datetime

from podman_mcp.domain.entities.volume import VolumeDetails, VolumeSummary
from podman_mcp.domain.exceptions import (
    DomainError,
    ResourceConflictError,
    ResourceInUseError,
    ResourceNotFoundError,
)
from podman_mcp.domain.value_objects.container_config import LabelMap
from podman_mcp.domain.value_objects.identifiers import VolumeName


class FakeVolumePort:
    """In-memory fake implementing VolumePort for isolated async unit tests."""

    def __init__(
        self,
        *,
        volumes: list[VolumeDetails] | None = None,
        in_use_volumes: set[str] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.volumes: dict[str, VolumeDetails] = {v.name: v for v in (volumes or [])}
        self.in_use_volumes: set[str] = set(in_use_volumes or set())
        self.error = error

    def _raise_if_fault(self) -> None:
        if self.error is not None:
            raise self.error

    async def list_volumes(self) -> list[VolumeSummary]:
        self._raise_if_fault()
        return [
            VolumeSummary(
                name=v.name,
                driver=v.driver,
                scope=v.scope,
                anonymous=v.anonymous,
                created_at=v.created_at,
            )
            for v in self.volumes.values()
        ]

    async def volume_exists(self, name: str) -> bool:
        self._raise_if_fault()
        return name in self.volumes

    async def inspect_volume(self, name: str) -> VolumeDetails:
        self._raise_if_fault()
        if name not in self.volumes:
            raise ResourceNotFoundError(f"Volume '{name}' does not exist locally.")
        return self.volumes[name]

    async def create_volume(
        self,
        name: VolumeName,
        *,
        labels: LabelMap | None = None,
    ) -> VolumeDetails:
        self._raise_if_fault()
        if name.value in self.volumes:
            raise ResourceConflictError(f"Volume '{name.value}' already exists locally.")
        details = VolumeDetails(
            name=name.value,
            driver="local",
            scope="local",
            anonymous=False,
            labels=labels.as_dict() if labels is not None else {},
            options={},
            created_at=datetime.now(UTC),
        )
        self.volumes[details.name] = details
        return details

    async def remove_volume(self, name: str) -> None:
        self._raise_if_fault()
        if name not in self.volumes:
            raise ResourceNotFoundError(f"Volume '{name}' does not exist locally.")
        if name in self.in_use_volumes:
            raise ResourceInUseError(f"Volume '{name}' is currently mounted by a container.")
        del self.volumes[name]

    def set_error(self, error: DomainError | None) -> None:
        self.error = error
