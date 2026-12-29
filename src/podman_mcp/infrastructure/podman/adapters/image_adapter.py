from __future__ import annotations

import json
from urllib.parse import quote

from podman_mcp.domain.entities.image import (
    BuildImageResult,
    ImageDetails,
    ImageSummary,
    PullImageResult,
)
from podman_mcp.domain.exceptions import (
    BuildFailedError,
    PodmanRuntimeError,
    ResourceInUseError,
    ResourceNotFoundError,
)
from podman_mcp.domain.ports.progress import ProgressReporter
from podman_mcp.domain.services.redactor import SecretRedactor
from podman_mcp.domain.value_objects.images import ImageBuildTag, InlineDockerfile
from podman_mcp.infrastructure.podman.client import PodmanSocketClient
from podman_mcp.infrastructure.podman.exceptions import translate_podman_http_error
from podman_mcp.infrastructure.podman.mappers import map_image_details, map_image_summary
from podman_mcp.infrastructure.podman.stream import build_inline_dockerfile_tar

_REDACTOR = SecretRedactor()
_MAX_BUILD_ERROR_BYTES = 4096


def _quote_id(identifier: str) -> str:
    return quote(identifier, safe="")


def _short_id(image_id: str) -> str:
    return image_id.removeprefix("sha256:")[:12]


def _cap_tail_utf8(text: str, max_bytes: int) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    return encoded[-max_bytes:].decode("utf-8", errors="ignore")


class PodmanImageAdapter:
    """Driven adapter implementing ImagePort against Libpod REST API v5."""

    def __init__(self, client: PodmanSocketClient) -> None:
        self._client = client

    async def list_images(self) -> list[ImageSummary]:
        response = await self._client.request(
            "GET",
            "/images/json",
            timeout_category="default",
            resource="images",
            action="list images",
        )
        raw_items = response.json()
        if not isinstance(raw_items, list):
            raise PodmanRuntimeError("Podman returned an unexpected image list format.")
        return [map_image_summary(item) for item in raw_items if isinstance(item, dict)]

    async def image_exists(self, reference: str) -> bool:
        response = await self._client.request(
            "GET",
            f"/images/{_quote_id(reference)}/exists",
            timeout_category="default",
            resource=f"image '{reference}'",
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
            resource=f"image '{reference}'",
            action="check image existence",
        )

    async def inspect_image(self, identifier: str) -> ImageDetails:
        response = await self._client.request(
            "GET",
            f"/images/{_quote_id(identifier)}/json",
            timeout_category="default",
            resource=f"image '{identifier}'",
            action="inspect image",
        )
        data = response.json()
        if not isinstance(data, dict):
            raise PodmanRuntimeError("Podman returned an unexpected image inspect format.")
        return map_image_details(data)

    async def pull_image(
        self,
        reference: str,
        *,
        normalized_reference: str,
        progress: ProgressReporter | None = None,
    ) -> PullImageResult:
        pulled_id = ""
        step = 0.0
        async with self._client.stream(
            "POST",
            "/images/pull",
            params={"reference": normalized_reference, "tlsVerify": "true"},
            timeout_category="pull",
            resource=f"image '{normalized_reference}'",
            action="pull image",
        ) as response:
            async for line in response.aiter_lines():
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    event = json.loads(stripped)
                except json.JSONDecodeError:
                    continue
                if not isinstance(event, dict):
                    continue
                if event.get("error"):
                    err_text = _REDACTOR.sanitize_error_text(str(event["error"]))
                    lower = err_text.lower()
                    if any(
                        marker in lower
                        for marker in (
                            "not found",
                            "manifest unknown",
                            "unauthorized",
                            "requested access to the resource is denied",
                        )
                    ):
                        raise ResourceNotFoundError(
                            f"Remote image '{normalized_reference}' could not be pulled: {err_text}"
                        )
                    raise PodmanRuntimeError(
                        f"Failed to pull image '{normalized_reference}': {err_text}"
                    )
                if event.get("id"):
                    pulled_id = str(event["id"])
                elif isinstance(event.get("images"), list) and event["images"]:
                    pulled_id = str(event["images"][0])
                if event.get("stream") and progress is not None:
                    step += 1.0
                    msg = _REDACTOR.sanitize_error_text(str(event["stream"]).strip())
                    if msg:
                        await progress.report(step, None, msg)

        if not pulled_id:
            details = await self.inspect_image(normalized_reference)
            pulled_id = details.id

        return PullImageResult(
            id=pulled_id,
            short_id=_short_id(pulled_id),
            reference=reference,
            normalized_reference=normalized_reference,
        )

    async def build_image(
        self,
        tag: ImageBuildTag,
        dockerfile: InlineDockerfile,
        *,
        no_cache: bool = False,
        progress: ProgressReporter | None = None,
    ) -> BuildImageResult:
        tar_payload = build_inline_dockerfile_tar(dockerfile.content)
        log_lines: list[str] = []
        step = 0.0

        async with self._client.stream(
            "POST",
            "/build",
            params={
                "t": tag.value,
                "dockerfile": "Dockerfile",
                "rm": "true",
                "nocache": "true" if no_cache else "false",
            },
            content=tar_payload,
            headers={"Content-Type": "application/x-tar"},
            timeout_category="build",
            resource=f"image '{tag.value}'",
            action="build image",
        ) as response:
            async for line in response.aiter_lines():
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    event = json.loads(stripped)
                except json.JSONDecodeError:
                    log_lines.append(stripped)
                    continue
                if not isinstance(event, dict):
                    continue
                if event.get("error"):
                    raw_err = str(event["error"])
                    combined = "\n".join([*log_lines[-20:], raw_err]).strip()
                    sanitized = _cap_tail_utf8(
                        _REDACTOR.sanitize_error_text(combined),
                        _MAX_BUILD_ERROR_BYTES,
                    )
                    raise BuildFailedError(f"Image build failed: {sanitized}")
                if event.get("stream"):
                    msg = str(event["stream"]).strip()
                    if msg:
                        log_lines.append(msg)
                        if progress is not None:
                            step += 1.0
                            await progress.report(step, None, _REDACTOR.sanitize_error_text(msg))

        details = await self.inspect_image(tag.value)
        return BuildImageResult(
            id=details.id,
            short_id=details.short_id,
            name=tag.name,
            tag=tag.tag,
            reference=tag.value,
        )

    async def remove_image(self, identifier: str) -> None:
        response = await self._client.request(
            "DELETE",
            f"/images/{_quote_id(identifier)}",
            params={"force": "false"},
            timeout_category="default",
            resource=f"image '{identifier}'",
            action="remove image",
            raise_for_status=False,
        )
        if response.status_code == 409:
            raise ResourceInUseError(
                f"Cannot remove image '{identifier}': it is currently referenced by a container."
            )
        if response.status_code >= 300:
            raise translate_podman_http_error(
                response.status_code,
                response.content,
                resource=f"image '{identifier}'",
                action="remove image",
            )
