from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime

from podman_mcp.domain.entities.container import (
    ContainerCreateSpec,
    ContainerDetails,
    ContainerLogResult,
    ContainerNetworkAttachment,
    ContainerState,
    ContainerSummary,
    ExecResult,
    PortBinding,
    VolumeMountInfo,
)
from podman_mcp.domain.exceptions import (
    DomainError,
    InvalidResourceStateError,
    ResourceConflictError,
    ResourceNotFoundError,
)
from podman_mcp.domain.value_objects.container_config import CommandArgs, ContainerPath


class FakeContainerPort:
    """In-memory fake implementing ContainerPort for isolated async unit tests."""

    def __init__(
        self,
        *,
        local_images: set[str] | None = None,
        containers: list[ContainerDetails] | None = None,
        error: Exception | None = None,
        start_error: Exception | None = None,
        remove_error: Exception | None = None,
        logs_by_container: dict[str, list[str]] | None = None,
        exec_response: tuple[int, str, str] | None = None,
    ) -> None:
        self.local_images: set[str] = set(local_images or set())
        self.containers: dict[str, ContainerDetails] = {c.name: c for c in (containers or [])}
        self.error = error
        self.start_error = start_error
        self.remove_error = remove_error
        self.logs_by_container: dict[str, list[str]] = dict(logs_by_container or {})
        self.exec_response: tuple[int, str, str] = exec_response or (0, "ok\n", "")
        self.last_timeout_seconds: int | None = None
        self.last_exec_timeout_seconds: float | None = None
        self._counter = len(self.containers)

    def _raise_if_fault(self) -> None:
        if self.error is not None:
            raise self.error

    def _find(self, identifier: str) -> ContainerDetails:
        if identifier in self.containers:
            return self.containers[identifier]
        for container in self.containers.values():
            if container.id == identifier or container.short_id == identifier:
                return container
        raise ResourceNotFoundError(f"Container '{identifier}' does not exist locally.")

    async def list_containers(self, *, all_containers: bool = True) -> list[ContainerSummary]:
        self._raise_if_fault()
        results: list[ContainerSummary] = []
        for c in self.containers.values():
            if not all_containers and c.state is not ContainerState.RUNNING:
                continue
            results.append(
                ContainerSummary(
                    id=c.id,
                    short_id=c.short_id,
                    name=c.name,
                    image=c.image,
                    state=c.state,
                    status="Up" if c.state is ContainerState.RUNNING else c.state.value.title(),
                    ports=c.ports,
                    created_at=c.created_at,
                )
            )
        return results

    async def image_exists(self, reference: str) -> bool:
        self._raise_if_fault()
        return reference in self.local_images

    async def create_container(self, spec: ContainerCreateSpec) -> ContainerDetails:
        self._raise_if_fault()
        if spec.name.value in self.containers:
            raise ResourceConflictError(f"Container '{spec.name.value}' already exists.")
        self._counter += 1
        full_id = f"{self._counter:064x}"
        now = datetime.now(UTC)
        ports = tuple(
            PortBinding(
                host_ip=p.host_ip,
                host_port=p.host_port,
                container_port=p.container_port,
                protocol=p.protocol,
            )
            for p in spec.ports
        )
        volumes = tuple(
            VolumeMountInfo(
                name=v.volume_name.value,
                target_path=v.target_path.value,
                read_only=v.read_only,
            )
            for v in spec.volumes
        )
        networks = (
            (
                ContainerNetworkAttachment(
                    network_name=spec.network.value, ip_address=None, aliases=()
                ),
            )
            if spec.network is not None
            else ()
        )
        details = ContainerDetails(
            id=full_id,
            short_id=full_id[:12],
            name=spec.name.value,
            image=spec.image.value,
            image_id="sha256:" + "1" * 64,
            state=ContainerState.CREATED,
            running=False,
            exit_code=None,
            created_at=now,
            started_at=None,
            finished_at=None,
            command=spec.command.args if spec.command else (),
            ports=ports,
            env=dict(spec.env),
            volumes=volumes,
            networks=networks,
            labels={},
            restart_count=0,
            rootless=True,
        )
        self.containers[details.name] = details
        return details

    async def inspect_container(self, identifier: str) -> ContainerDetails:
        self._raise_if_fault()
        return self._find(identifier)

    async def start_container(self, identifier: str) -> ContainerDetails:
        self._raise_if_fault()
        if self.start_error is not None:
            raise self.start_error
        container = self._find(identifier)
        if container.state not in {
            ContainerState.CREATED,
            ContainerState.STOPPED,
            ContainerState.EXITED,
        }:
            raise InvalidResourceStateError("Container cannot be started from its current state.")
        updated = replace(
            container,
            state=ContainerState.RUNNING,
            running=True,
            started_at=datetime.now(UTC),
        )
        self.containers[updated.name] = updated
        return updated

    async def stop_container(
        self, identifier: str, *, timeout_seconds: int = 10
    ) -> ContainerDetails:
        self._raise_if_fault()
        self.last_timeout_seconds = timeout_seconds
        container = self._find(identifier)
        if container.state not in {
            ContainerState.RUNNING,
            ContainerState.PAUSED,
            ContainerState.RESTARTING,
        }:
            raise InvalidResourceStateError("Container is not running.")
        updated = replace(
            container,
            state=ContainerState.STOPPED,
            running=False,
            finished_at=datetime.now(UTC),
            exit_code=0,
        )
        self.containers[updated.name] = updated
        return updated

    async def restart_container(
        self, identifier: str, *, timeout_seconds: int = 10
    ) -> ContainerDetails:
        self._raise_if_fault()
        self.last_timeout_seconds = timeout_seconds
        container = self._find(identifier)
        updated = replace(
            container,
            state=ContainerState.RUNNING,
            running=True,
            started_at=datetime.now(UTC),
            restart_count=container.restart_count + 1,
        )
        self.containers[updated.name] = updated
        return updated

    async def remove_container(self, identifier: str) -> None:
        self._raise_if_fault()
        if self.remove_error is not None:
            raise self.remove_error
        container = self._find(identifier)
        if container.state in {
            ContainerState.RUNNING,
            ContainerState.PAUSED,
            ContainerState.RESTARTING,
        }:
            raise InvalidResourceStateError(
                "Container is currently active; stop it before removing."
            )
        del self.containers[container.name]

    async def get_logs(
        self,
        identifier: str,
        *,
        tail: int = 100,
        stdout: bool = True,
        stderr: bool = True,
        timestamps: bool = False,
        max_bytes: int = 65_536,
    ) -> ContainerLogResult:
        self._raise_if_fault()
        container = self._find(identifier)
        all_lines = self.logs_by_container.get(container.name, [])
        selected = all_lines[-tail:]
        joined = "\n".join(selected).encode("utf-8")
        truncated = len(joined) > max_bytes
        if truncated:
            joined = joined[:max_bytes]
            selected = joined.decode("utf-8", errors="ignore").splitlines()
        return ContainerLogResult(
            container=container.name,
            lines=tuple(selected),
            returned_lines=len(selected),
            returned_bytes=len("\n".join(selected).encode("utf-8")),
            truncated=truncated,
            truncation_reason=(
                f"Output truncated to maximum limit of {max_bytes} bytes." if truncated else None
            ),
        )

    async def exec_command(
        self,
        identifier: str,
        *,
        command: CommandArgs,
        env: Mapping[str, str] | None = None,
        workdir: ContainerPath | None = None,
        timeout_seconds: float = 30.0,
        max_output_bytes: int = 65_536,
    ) -> ExecResult:
        self._raise_if_fault()
        self.last_exec_timeout_seconds = timeout_seconds
        container = self._find(identifier)
        if container.state is not ContainerState.RUNNING:
            raise InvalidResourceStateError(
                "Cannot execute commands in a container that is not running."
            )
        exit_code, out, err = self.exec_response
        out_bytes = out.encode("utf-8")
        err_bytes = err.encode("utf-8")
        truncated = (len(out_bytes) + len(err_bytes)) > max_output_bytes
        if truncated:
            remaining = max_output_bytes
            out_bytes = out_bytes[:remaining]
            remaining -= len(out_bytes)
            err_bytes = err_bytes[:remaining]
        return ExecResult(
            container=container.name,
            command=command.args,
            exit_code=exit_code,
            stdout=out_bytes.decode("utf-8", errors="ignore"),
            stderr=err_bytes.decode("utf-8", errors="ignore"),
            truncated=truncated,
        )

    def set_error(self, error: DomainError | None) -> None:
        self.error = error
