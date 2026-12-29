from __future__ import annotations

from podman_mcp.domain.entities.container import ContainerDetails, ContainerState
from podman_mcp.domain.exceptions import (
    ConfirmationRequiredError,
    InvalidResourceStateError,
    ValidationError,
)
from podman_mcp.domain.ports.container_port import ContainerPort
from podman_mcp.domain.value_objects.identifiers import ContainerIdOrName

_MIN_STOP_TIMEOUT = 1
_MAX_STOP_TIMEOUT = 60
_DEFAULT_STOP_TIMEOUT = 10

_STARTABLE_STATES = frozenset(
    {ContainerState.CREATED, ContainerState.STOPPED, ContainerState.EXITED}
)
_STOPPABLE_STATES = frozenset(
    {ContainerState.RUNNING, ContainerState.PAUSED, ContainerState.RESTARTING}
)
_RESTARTABLE_STATES = frozenset(
    {
        ContainerState.CREATED,
        ContainerState.RUNNING,
        ContainerState.STOPPED,
        ContainerState.EXITED,
    }
)
_ACTIVE_UNREMOVABLE_STATES = frozenset(
    {ContainerState.RUNNING, ContainerState.PAUSED, ContainerState.RESTARTING}
)


def _validate_stop_timeout(timeout_seconds: int | None) -> int:
    effective = _DEFAULT_STOP_TIMEOUT if timeout_seconds is None else timeout_seconds
    if effective < _MIN_STOP_TIMEOUT or effective > _MAX_STOP_TIMEOUT:
        raise ValidationError(
            f"Invalid timeout_seconds {effective}: must be between "
            f"{_MIN_STOP_TIMEOUT} and {_MAX_STOP_TIMEOUT}.",
            hint=f"Provide timeout_seconds between {_MIN_STOP_TIMEOUT} and {_MAX_STOP_TIMEOUT}.",
        )
    return effective


class StartContainerUseCase:
    def __init__(self, port: ContainerPort) -> None:
        self._port = port

    async def execute(self, container: str) -> ContainerDetails:
        target = ContainerIdOrName(container)
        current = await self._port.inspect_container(target.value)
        if current.state not in _STARTABLE_STATES:
            raise InvalidResourceStateError(
                f"Container '{current.name}' cannot be started from its current state "
                f"('{current.state.value}')."
            )
        return await self._port.start_container(target.value)


class StopContainerUseCase:
    def __init__(self, port: ContainerPort) -> None:
        self._port = port

    async def execute(
        self,
        container: str,
        *,
        confirm: bool = False,
        timeout_seconds: int | None = None,
    ) -> ContainerDetails:
        target = ContainerIdOrName(container)
        effective_timeout = _validate_stop_timeout(timeout_seconds)
        if confirm is not True:
            raise ConfirmationRequiredError(
                f"Stopping container '{target.value}' requires explicit confirmation "
                "(confirm=true)."
            )
        current = await self._port.inspect_container(target.value)
        if current.state not in _STOPPABLE_STATES:
            raise InvalidResourceStateError(
                f"Container '{current.name}' is not running (current state: '{current.state.value}')."
            )
        return await self._port.stop_container(target.value, timeout_seconds=effective_timeout)


class RestartContainerUseCase:
    def __init__(self, port: ContainerPort) -> None:
        self._port = port

    async def execute(
        self,
        container: str,
        *,
        timeout_seconds: int | None = None,
    ) -> ContainerDetails:
        target = ContainerIdOrName(container)
        effective_timeout = _validate_stop_timeout(timeout_seconds)
        current = await self._port.inspect_container(target.value)
        if current.state not in _RESTARTABLE_STATES:
            raise InvalidResourceStateError(
                f"Container '{current.name}' cannot be restarted from state "
                f"('{current.state.value}')."
            )
        return await self._port.restart_container(target.value, timeout_seconds=effective_timeout)


class RemoveContainerUseCase:
    def __init__(self, port: ContainerPort) -> None:
        self._port = port

    async def execute(self, container: str, *, confirm: bool = False) -> ContainerDetails:
        target = ContainerIdOrName(container)
        if confirm is not True:
            raise ConfirmationRequiredError(
                f"Removing container '{target.value}' requires explicit confirmation "
                "(confirm=true)."
            )
        current = await self._port.inspect_container(target.value)
        if current.state in _ACTIVE_UNREMOVABLE_STATES:
            raise InvalidResourceStateError(
                f"Container '{current.name}' is currently active ('{current.state.value}'); "
                "stop it before removing."
            )
        await self._port.remove_container(target.value)
        return current
