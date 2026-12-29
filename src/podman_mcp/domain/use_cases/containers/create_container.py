from __future__ import annotations

from collections.abc import Mapping, Sequence

from podman_mcp.domain.entities.container import ContainerCreateSpec, ContainerDetails
from podman_mcp.domain.exceptions import (
    DomainError,
    ImageNotLocalError,
    PodmanRuntimeError,
)
from podman_mcp.domain.ports.container_port import ContainerPort
from podman_mcp.domain.value_objects.container_config import (
    CommandArgs,
    EnvVarKey,
    EnvVarValue,
    PortMapping,
    VolumeMount,
)
from podman_mcp.domain.value_objects.identifiers import ContainerName, NetworkName
from podman_mcp.domain.value_objects.images import ImageReference


class CreateContainerUseCase:
    def __init__(self, port: ContainerPort) -> None:
        self._port = port

    async def execute(
        self,
        *,
        name: str,
        image: str,
        command: Sequence[str] | None = None,
        ports: Sequence[PortMapping] = (),
        env: Mapping[str, str] | None = None,
        volumes: Sequence[VolumeMount] = (),
        network: str | None = None,
        start: bool = True,
    ) -> ContainerDetails:
        validated_name = ContainerName(name)
        validated_image = ImageReference(image)
        validated_command = CommandArgs.from_sequence(command) if command is not None else None
        validated_network = NetworkName(network) if network is not None else None

        validated_env: dict[str, str] = {}
        if env:
            for key, value in env.items():
                validated_env[EnvVarKey(key).value] = EnvVarValue(value).value

        # FR-013: Never auto-pull missing images on container creation.
        if not await self._port.image_exists(validated_image.value):
            raise ImageNotLocalError(
                f"Image '{validated_image.value}' does not exist in local Podman storage."
            )

        spec = ContainerCreateSpec(
            name=validated_name,
            image=validated_image,
            command=validated_command,
            ports=tuple(ports),
            env=validated_env,
            volumes=tuple(volumes),
            network=validated_network,
            start=start,
        )

        created = await self._port.create_container(spec)
        if not start:
            return created

        try:
            return await self._port.start_container(created.name)
        except Exception as start_exc:
            cleanup_failed = False
            try:
                await self._port.remove_container(created.name)
            except Exception:
                cleanup_failed = True

            if isinstance(start_exc, DomainError):
                if cleanup_failed:
                    base_hint = start_exc.hint or ""
                    cleanup_note = (
                        f"Best-effort cleanup could not remove unstarted container "
                        f"'{created.name}'; remove it manually with remove_container."
                    )
                    combined_hint = f"{base_hint} {cleanup_note}".strip()
                    raise type(start_exc)(
                        start_exc.message, code=start_exc.code, hint=combined_hint
                    ) from start_exc
                raise

            hint = (
                f"Best-effort cleanup could not remove unstarted container '{created.name}'; "
                "remove it manually with remove_container."
                if cleanup_failed
                else "The unstarted container was automatically rolled back."
            )
            raise PodmanRuntimeError(
                f"Container '{created.name}' was created but failed to start.",
                hint=hint,
            ) from start_exc
