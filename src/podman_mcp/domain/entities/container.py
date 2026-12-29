from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from podman_mcp.domain.value_objects.container_config import (
    CommandArgs,
    PortMapping,
    VolumeMount,
)
from podman_mcp.domain.value_objects.identifiers import ContainerName, NetworkName
from podman_mcp.domain.value_objects.images import ImageReference


class ContainerState(StrEnum):
    CREATED = "created"
    RUNNING = "running"
    PAUSED = "paused"
    RESTARTING = "restarting"
    EXITED = "exited"
    STOPPED = "stopped"
    DEAD = "dead"
    UNKNOWN = "unknown"

    @classmethod
    def from_raw(cls, value: str | None) -> ContainerState:
        if not value:
            return cls.UNKNOWN
        normalized = value.strip().lower()
        try:
            return cls(normalized)
        except ValueError:
            return cls.UNKNOWN


@dataclass(frozen=True, slots=True)
class PortBinding:
    host_ip: str
    host_port: int
    container_port: int
    protocol: str


@dataclass(frozen=True, slots=True)
class VolumeMountInfo:
    name: str
    target_path: str
    read_only: bool


@dataclass(frozen=True, slots=True)
class ContainerNetworkAttachment:
    network_name: str
    ip_address: str | None
    aliases: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ContainerSummary:
    id: str
    short_id: str
    name: str
    image: str
    state: ContainerState
    status: str
    ports: tuple[PortBinding, ...]
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ContainerDetails:
    id: str
    short_id: str
    name: str
    image: str
    image_id: str
    state: ContainerState
    running: bool
    exit_code: int | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    command: tuple[str, ...]
    ports: tuple[PortBinding, ...]
    env: dict[str, str]
    volumes: tuple[VolumeMountInfo, ...]
    networks: tuple[ContainerNetworkAttachment, ...]
    labels: dict[str, str]
    restart_count: int
    rootless: bool


@dataclass(frozen=True, slots=True)
class ContainerCreateSpec:
    name: ContainerName
    image: ImageReference
    command: CommandArgs | None = None
    ports: tuple[PortMapping, ...] = ()
    env: dict[str, str] = field(default_factory=dict)
    volumes: tuple[VolumeMount, ...] = ()
    network: NetworkName | None = None
    start: bool = True


@dataclass(frozen=True, slots=True)
class ContainerLogResult:
    container: str
    lines: tuple[str, ...]
    returned_lines: int
    returned_bytes: int
    truncated: bool
    truncation_reason: str | None = None


@dataclass(frozen=True, slots=True)
class ExecResult:
    container: str
    command: tuple[str, ...]
    exit_code: int
    stdout: str
    stderr: str
    truncated: bool
