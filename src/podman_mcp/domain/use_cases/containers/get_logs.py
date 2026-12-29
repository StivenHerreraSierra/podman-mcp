from __future__ import annotations

from podman_mcp.domain.entities.container import ContainerLogResult
from podman_mcp.domain.exceptions import ValidationError
from podman_mcp.domain.ports.container_port import ContainerPort
from podman_mcp.domain.services.redactor import SecretRedactor
from podman_mcp.domain.value_objects.identifiers import ContainerIdOrName


class GetContainerLogsUseCase:
    def __init__(
        self,
        port: ContainerPort,
        redactor: SecretRedactor,
        *,
        default_log_lines: int = 100,
        max_log_lines: int = 1000,
        max_log_bytes: int = 65_536,
    ) -> None:
        self._port = port
        self._redactor = redactor
        self._default_log_lines = default_log_lines
        self._max_log_lines = max_log_lines
        self._max_log_bytes = max_log_bytes

    async def execute(
        self,
        container: str,
        *,
        tail: int | None = None,
        stdout: bool = True,
        stderr: bool = True,
        timestamps: bool = False,
    ) -> ContainerLogResult:
        target = ContainerIdOrName(container)
        effective_tail = self._default_log_lines if tail is None else tail
        if effective_tail < 1 or effective_tail > self._max_log_lines:
            raise ValidationError(
                f"Invalid tail {effective_tail}: must be between 1 and {self._max_log_lines}.",
                hint=f"Provide a tail value between 1 and {self._max_log_lines}.",
            )
        if not stdout and not stderr:
            raise ValidationError(
                "Invalid log stream selection: at least one of 'stdout' or 'stderr' must be true."
            )

        raw_result = await self._port.get_logs(
            target.value,
            tail=effective_tail,
            stdout=stdout,
            stderr=stderr,
            timestamps=timestamps,
            max_bytes=self._max_log_bytes,
        )

        redacted_lines = [self._redactor.redact_text(line) for line in raw_result.lines]
        bounded_lines: list[str] = []
        used_bytes = 0
        truncated = raw_result.truncated

        for line in redacted_lines:
            sep = 1 if bounded_lines else 0
            line_bytes = line.encode("utf-8")
            if used_bytes + sep + len(line_bytes) > self._max_log_bytes:
                truncated = True
                remaining = self._max_log_bytes - used_bytes - sep
                if remaining > 0:
                    partial = line_bytes[:remaining].decode("utf-8", errors="ignore")
                    if partial:
                        bounded_lines.append(partial)
                        used_bytes += sep + len(partial.encode("utf-8"))
                break
            bounded_lines.append(line)
            used_bytes += sep + len(line_bytes)

        reason = (
            raw_result.truncation_reason
            or f"Log output truncated to maximum limit of {self._max_log_bytes} bytes."
            if truncated
            else None
        )
        return ContainerLogResult(
            container=raw_result.container,
            lines=tuple(bounded_lines),
            returned_lines=len(bounded_lines),
            returned_bytes=used_bytes,
            truncated=truncated,
            truncation_reason=reason,
        )
