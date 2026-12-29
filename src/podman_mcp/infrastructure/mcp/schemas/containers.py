from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from podman_mcp.domain.entities.container import (
    ContainerDetails,
    ContainerSummary,
    PortBinding,
)
from podman_mcp.domain.entities.pagination import Page
from podman_mcp.infrastructure.mcp.schemas.common import PaginationSchema


class PortBindingSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host_ip: str = Field(description="Host bind IP address.")
    host_port: int = Field(description="Published host port.")
    container_port: int = Field(description="Exposed container port.")
    protocol: str = Field(description="Transport protocol ('tcp' or 'udp').")

    @classmethod
    def from_domain(cls, binding: PortBinding) -> PortBindingSchema:
        return cls(
            host_ip=binding.host_ip,
            host_port=binding.host_port,
            container_port=binding.container_port,
            protocol=binding.protocol,
        )


class VolumeMountInfoSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Named Podman volume name.")
    target_path: str = Field(description="Absolute container mount target path.")
    read_only: bool = Field(description="Whether the volume is mounted read-only.")


class ContainerNetworkAttachmentSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    network_name: str = Field(description="Attached Podman network name.")
    ip_address: str | None = Field(default=None, description="Assigned container IP address.")
    aliases: list[str] = Field(description="Container DNS aliases on this network.")


class ContainerSummarySchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Full container identifier.")
    short_id: str = Field(description="Short 12-character container identifier.")
    name: str = Field(description="Exact container name.")
    image: str = Field(description="Source image reference.")
    state: str = Field(description="Normalized container lifecycle state.")
    status: str = Field(description="Human-readable container status text.")
    ports: list[PortBindingSchema] = Field(description="Published port mappings.")
    created_at: str = Field(description="UTC ISO-8601 creation timestamp.")

    @classmethod
    def from_domain(cls, summary: ContainerSummary) -> ContainerSummarySchema:
        return cls(
            id=summary.id,
            short_id=summary.short_id,
            name=summary.name,
            image=summary.image,
            state=summary.state.value,
            status=summary.status,
            ports=[PortBindingSchema.from_domain(p) for p in summary.ports],
            created_at=summary.created_at.isoformat(),
        )


class ListContainersData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    containers: list[ContainerSummarySchema] = Field(description="Paginated list of containers.")
    pagination: PaginationSchema = Field(description="Pagination metadata.")

    @classmethod
    def from_page(cls, page: Page[ContainerSummary]) -> ListContainersData:
        return cls(
            containers=[ContainerSummarySchema.from_domain(c) for c in page.items],
            pagination=PaginationSchema(
                total=page.total,
                limit=page.limit,
                offset=page.offset,
                returned=page.returned,
                has_more=page.has_more,
                next_offset=page.next_offset,
            ),
        )


class CreateContainerData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Full container identifier.")
    short_id: str = Field(description="Short 12-character container identifier.")
    name: str = Field(description="Exact container name.")
    image: str = Field(description="Source local image reference.")
    state: str = Field(description="Current container lifecycle state.")
    started: bool = Field(description="Whether the container was started in detached mode.")


class ContainerDetailsSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Full container identifier.")
    short_id: str = Field(description="Short 12-character container identifier.")
    name: str = Field(description="Exact container name.")
    image: str = Field(description="Source image reference.")
    image_id: str = Field(description="Resolved local image ID.")
    state: str = Field(description="Normalized container lifecycle state.")
    running: bool = Field(description="Whether the container is currently running.")
    exit_code: int | None = Field(default=None, description="Last exit code if stopped.")
    created_at: str = Field(description="UTC ISO-8601 creation timestamp.")
    started_at: str | None = Field(default=None, description="Last start UTC timestamp.")
    finished_at: str | None = Field(default=None, description="Last finish UTC timestamp.")
    command: list[str] = Field(description="Redacted container command arguments.")
    ports: list[PortBindingSchema] = Field(description="Published port bindings.")
    env: dict[str, str] = Field(description="Redacted container environment variables.")
    volumes: list[VolumeMountInfoSchema] = Field(description="Attached named Podman volumes.")
    networks: list[ContainerNetworkAttachmentSchema] = Field(
        description="Connected Podman networks."
    )
    labels: dict[str, str] = Field(description="Redacted container labels.")
    restart_count: int = Field(description="Number of container restarts.")
    rootless: bool = Field(description="Confirmed rootless execution mode.")

    @classmethod
    def from_domain(cls, details: ContainerDetails) -> ContainerDetailsSchema:
        return cls(
            id=details.id,
            short_id=details.short_id,
            name=details.name,
            image=details.image,
            image_id=details.image_id,
            state=details.state.value,
            running=details.running,
            exit_code=details.exit_code,
            created_at=details.created_at.isoformat(),
            started_at=details.started_at.isoformat() if details.started_at else None,
            finished_at=details.finished_at.isoformat() if details.finished_at else None,
            command=list(details.command),
            ports=[PortBindingSchema.from_domain(p) for p in details.ports],
            env=dict(details.env),
            volumes=[
                VolumeMountInfoSchema(name=v.name, target_path=v.target_path, read_only=v.read_only)
                for v in details.volumes
            ],
            networks=[
                ContainerNetworkAttachmentSchema(
                    network_name=n.network_name,
                    ip_address=n.ip_address,
                    aliases=list(n.aliases),
                )
                for n in details.networks
            ],
            labels=dict(details.labels),
            restart_count=details.restart_count,
            rootless=details.rootless,
        )


class ContainerStateChangeData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Full container identifier.")
    name: str = Field(description="Exact container name.")
    state: str = Field(description="Resulting container lifecycle state.")


class RemoveContainerData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Removed container identifier.")
    name: str = Field(description="Removed container name.")
    removed: bool = Field(default=True, description="Confirmation that removal succeeded.")


class ContainerLogsData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    container: str = Field(description="Container name or identifier.")
    lines: list[str] = Field(description="Redacted log lines.")
    returned_lines: int = Field(description="Number of log lines returned.")
    returned_bytes: int = Field(description="UTF-8 byte length of returned log lines.")
    truncated: bool = Field(description="True when log output was capped by byte limit.")
    truncation_reason: str | None = Field(
        default=None, description="Explanation when output was truncated."
    )


class ExecCommandData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    container: str = Field(description="Target container name or identifier.")
    command: list[str] = Field(description="Executed command argument list.")
    exit_code: int = Field(description="Process exit status code.")
    stdout: str = Field(description="Redacted, bounded standard output.")
    stderr: str = Field(description="Redacted, bounded standard error.")
    truncated: bool = Field(description="True when stdout or stderr hit the byte cap.")
