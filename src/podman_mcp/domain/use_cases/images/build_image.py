from __future__ import annotations

from podman_mcp.domain.entities.image import BuildImageResult
from podman_mcp.domain.exceptions import BuildFailedError, ResourceConflictError
from podman_mcp.domain.ports.image_port import ImagePort
from podman_mcp.domain.ports.progress import ProgressReporter
from podman_mcp.domain.services.redactor import SecretRedactor
from podman_mcp.domain.value_objects.images import ImageBuildTag, InlineDockerfile

_MAX_BUILD_ERROR_BYTES = 4096


def _cap_tail_utf8(text: str, max_bytes: int) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    return encoded[-max_bytes:].decode("utf-8", errors="ignore")


class BuildImageUseCase:
    def __init__(
        self,
        port: ImagePort,
        redactor: SecretRedactor,
        *,
        max_dockerfile_bytes: int = 262_144,
    ) -> None:
        self._port = port
        self._redactor = redactor
        self._max_dockerfile_bytes = max_dockerfile_bytes

    async def execute(
        self,
        *,
        tag: str,
        dockerfile: str,
        no_cache: bool = False,
        progress: ProgressReporter | None = None,
    ) -> BuildImageResult:
        validated_tag = ImageBuildTag(tag)
        validated_dockerfile = InlineDockerfile(dockerfile, max_bytes=self._max_dockerfile_bytes)

        if await self._port.image_exists(validated_tag.value):
            raise ResourceConflictError(
                f"Image tag '{validated_tag.value}' already exists locally."
            )

        try:
            return await self._port.build_image(
                validated_tag,
                validated_dockerfile,
                no_cache=no_cache,
                progress=progress,
            )
        except BuildFailedError as exc:
            sanitized = self._redactor.sanitize_error_text(exc.message)
            capped = _cap_tail_utf8(sanitized, _MAX_BUILD_ERROR_BYTES)
            raise BuildFailedError(capped, hint=exc.hint) from exc
