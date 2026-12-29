from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping
from urllib.parse import quote

from podman_mcp.domain.entities.container import (
    ContainerCreateSpec,
    ContainerDetails,
    ContainerLogResult,
    ContainerSummary,
    ExecResult,
)
from podman_mcp.domain.exceptions import PodmanRuntimeError
from podman_mcp.domain.value_objects.container_config import CommandArgs, ContainerPath
from podman_mcp.infrastructure.podman.client import PodmanSocketClient
from podman_mcp.infrastructure.podman.exceptions import translate_podman_http_error
from podman_mcp.infrastructure.podman.mappers import (
    build_container_create_payload,
    map_container_details,
    map_container_summary,
)
from podman_mcp.infrastructure.podman.stream import (
    demux_podman_stream,
    run_hijacked_exec_stream,
)

ExecStreamRunner = Callable[..., Awaitable[tuple[str, str, bool]]]


def _quote_id(identifier: str) -> str:
    return quote(identifier, safe="")


class PodmanContainerAdapter:
    """Driven adapter implementing ContainerPort against Libpod REST API v5."""

    def __init__(
        self,
        client: PodmanSocketClient,
        *,
        exec_stream_runner: ExecStreamRunner | None = None,
    ) -> None:
        self._client = client
        self._exec_stream_runner: ExecStreamRunner = (
            exec_stream_runner if exec_stream_runner is not None else run_hijacked_exec_stream
        )

    async def list_containers(self, *, all_containers: bool = True) -> list[ContainerSummary]:
        response = await self._client.request(
            "GET",
            "/containers/json",
            params={"all": "true" if all_containers else "false"},
            timeout_category="default",
            resource="containers",
            action="list containers",
        )
        raw_items = response.json()
        if not isinstance(raw_items, list):
            raise PodmanRuntimeError("Podman returned an unexpected container list format.")
        return [map_container_summary(item) for item in raw_items if isinstance(item, dict)]

    async def image_exists(self, reference: str) -> bool:
        response = await self._client.request(
            "GET",
            f"/images/{_quote_id(reference)}/exists",
            timeout_category="default",
            resource="image",
            action="check image existence",
            raise_for_status=False,
        )
        if response.status_code == 204:
            return True
        if response.status_code == 404:
            return False
        raise translate_podman_http_error(
            response.status_code,
            response.content,
            resource="image",
            action="check image existence",
        )

    async def create_container(self, spec: ContainerCreateSpec) -> ContainerDetails:
        payload = build_container_create_payload(spec)
        await self._client.request(
            "POST",
            "/containers/create",
            json_body=payload,
            timeout_category="default",
            resource=f"container '{spec.name.value}'",
            action="create container",
        )
        return await self.inspect_container(spec.name.value)

    async def inspect_container(self, identifier: str) -> ContainerDetails:
        response = await self._client.request(
            "GET",
            f"/containers/{_quote_id(identifier)}/json",
            timeout_category="default",
            resource=f"container '{identifier}'",
            action="inspect container",
        )
        data = response.json()
        if not isinstance(data, dict):
            raise PodmanRuntimeError("Podman returned an unexpected container inspect format.")
        return map_container_details(data)

    async def start_container(self, identifier: str) -> ContainerDetails:
        await self._client.request(
            "POST",
            f"/containers/{_quote_id(identifier)}/start",
            timeout_category="default",
            resource=f"container '{identifier}'",
            action="start container",
        )
        return await self.inspect_container(identifier)

    async def stop_container(
        self, identifier: str, *, timeout_seconds: int = 10
    ) -> ContainerDetails:
        timeout_override = max(self._client.timeouts.default, float(timeout_seconds) + 5.0)
        await self._client.request(
            "POST",
            f"/containers/{_quote_id(identifier)}/stop",
            params={"t": str(timeout_seconds)},
            timeout_category="default",
            timeout_override=timeout_override,
            resource=f"container '{identifier}'",
            action="stop container",
        )
        return await self.inspect_container(identifier)

    async def restart_container(
        self, identifier: str, *, timeout_seconds: int = 10
    ) -> ContainerDetails:
        timeout_override = max(self._client.timeouts.default, float(timeout_seconds) + 5.0)
        await self._client.request(
            "POST",
            f"/containers/{_quote_id(identifier)}/restart",
            params={"t": str(timeout_seconds)},
            timeout_category="default",
            timeout_override=timeout_override,
            resource=f"container '{identifier}'",
            action="restart container",
        )
        return await self.inspect_container(identifier)

    async def remove_container(self, identifier: str) -> None:
        await self._client.request(
            "DELETE",
            f"/containers/{_quote_id(identifier)}",
            params={"force": "false", "v": "false"},
            timeout_category="default",
            resource=f"container '{identifier}'",
            action="remove container",
        )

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
        response = await self._client.request(
            "GET",
            f"/containers/{_quote_id(identifier)}/logs",
            params={
                "stdout": "true" if stdout else "false",
                "stderr": "true" if stderr else "false",
                "tail": str(tail),
                "timestamps": "true" if timestamps else "false",
                "follow": "false",
            },
            timeout_category="default",
            resource=f"container '{identifier}'",
            action="get container logs",
        )
        out_text, err_text, truncated = demux_podman_stream(response.content, max_bytes=max_bytes)
        combined_lines = [
            *out_text.splitlines(),
            *err_text.splitlines(),
        ]
        joined_bytes = len("\n".join(combined_lines).encode("utf-8"))
        return ContainerLogResult(
            container=identifier,
            lines=tuple(combined_lines),
            returned_lines=len(combined_lines),
            returned_bytes=joined_bytes,
            truncated=truncated,
            truncation_reason=(
                f"Log output truncated to maximum limit of {max_bytes} bytes."
                if truncated
                else None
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
        create_body: dict[str, object] = {
            "AttachStdout": True,
            "AttachStderr": True,
            "AttachStdin": False,
            "Tty": False,
            "Cmd": list(command.args),
        }
        if env:
            create_body["Env"] = [f"{k}={v}" for k, v in env.items()]
        if workdir is not None:
            create_body["WorkingDir"] = workdir.value

        create_resp = await self._client.request(
            "POST",
            f"/containers/{_quote_id(identifier)}/exec",
            json_body=create_body,
            timeout_category="exec",
            timeout_override=timeout_seconds,
            resource=f"container '{identifier}'",
            action="create exec instance",
        )
        create_data = create_resp.json()
        exec_id = str(create_data.get("Id") or "") if isinstance(create_data, dict) else ""
        if not exec_id:
            raise PodmanRuntimeError("Podman did not return an exec instance identifier.")

        start_payload = json.dumps({"Detach": False, "Tty": False}).encode("utf-8")
        stdout, stderr, truncated = await self._exec_stream_runner(
            socket_path=self._client.socket_path,
            api_path=self._client.build_path(f"/exec/{_quote_id(exec_id)}/start"),
            payload=start_payload,
            timeout_seconds=timeout_seconds,
            max_output_bytes=max_output_bytes,
        )

        inspect_resp = await self._client.request(
            "GET",
            f"/exec/{_quote_id(exec_id)}/json",
            timeout_category="default",
            resource=f"exec '{exec_id}'",
            action="inspect exec instance",
        )
        inspect_data = inspect_resp.json()
        exit_code = int(inspect_data.get("ExitCode", 0)) if isinstance(inspect_data, dict) else 0
        return ExecResult(
            container=identifier,
            command=command.args,
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            truncated=truncated,
        )
