from __future__ import annotations

from collections.abc import Mapping, Sequence

from podman_mcp.domain.entities.container import ContainerState, ExecResult
from podman_mcp.domain.exceptions import InvalidResourceStateError, ValidationError
from podman_mcp.domain.ports.container_port import ContainerPort
from podman_mcp.domain.services.redactor import SecretRedactor
from podman_mcp.domain.value_objects.container_config import (
    CommandArgs,
    ContainerPath,
    EnvVarKey,
    EnvVarValue,
)
from podman_mcp.domain.value_objects.identifiers import ContainerIdOrName


class ExecContainerCommandUseCase:
    def __init__(
        self,
        port: ContainerPort,
        redactor: SecretRedactor,
        *,
        exec_timeout_seconds: float = 30.0,
        max_exec_timeout_seconds: float = 120.0,
        max_exec_output_bytes: int = 65_536,
    ) -> None:
        self._port = port
        self._redactor = redactor
        self._exec_timeout_seconds = exec_timeout_seconds
        self._max_exec_timeout_seconds = max_exec_timeout_seconds
        self._max_exec_output_bytes = max_exec_output_bytes

    async def execute(
        self,
        container: str,
        *,
        command: Sequence[str],
        env: Mapping[str, str] | None = None,
        workdir: str | None = None,
        timeout_seconds: int | None = None,
    ) -> ExecResult:
        target = ContainerIdOrName(container)
        validated_cmd = CommandArgs.from_sequence(command)
        validated_workdir = ContainerPath(workdir) if workdir is not None else None

        validated_env: dict[str, str] = {}
        if env:
            for key, value in env.items():
                validated_env[EnvVarKey(key).value] = EnvVarValue(value).value

        effective_timeout = (
            self._exec_timeout_seconds if timeout_seconds is None else float(timeout_seconds)
        )
        if effective_timeout < 1.0 or effective_timeout > self._max_exec_timeout_seconds:
            max_int = int(self._max_exec_timeout_seconds)
            raise ValidationError(
                f"Invalid timeout_seconds {timeout_seconds}: must be between 1 and {max_int}.",
                hint=f"Provide timeout_seconds between 1 and {max_int}.",
            )

        current = await self._port.inspect_container(target.value)
        if current.state is not ContainerState.RUNNING:
            raise InvalidResourceStateError(
                f"Cannot execute commands in container '{current.name}' because it is not running "
                f"(current state: '{current.state.value}')."
            )

        raw_result = await self._port.exec_command(
            target.value,
            command=validated_cmd,
            env=validated_env,
            workdir=validated_workdir,
            timeout_seconds=effective_timeout,
            max_output_bytes=self._max_exec_output_bytes,
        )

        redacted_stdout = self._redactor.redact_text(raw_result.stdout)
        redacted_stderr = self._redactor.redact_text(raw_result.stderr)

        out_bytes = redacted_stdout.encode("utf-8")
        err_bytes = redacted_stderr.encode("utf-8")
        truncated = raw_result.truncated
        if len(out_bytes) + len(err_bytes) > self._max_exec_output_bytes:
            truncated = True
            remaining = self._max_exec_output_bytes
            out_bytes = out_bytes[:remaining]
            remaining -= len(out_bytes)
            err_bytes = err_bytes[:remaining]

        return ExecResult(
            container=raw_result.container,
            command=raw_result.command,
            exit_code=raw_result.exit_code,
            stdout=out_bytes.decode("utf-8", errors="ignore"),
            stderr=err_bytes.decode("utf-8", errors="ignore"),
            truncated=truncated,
        )
