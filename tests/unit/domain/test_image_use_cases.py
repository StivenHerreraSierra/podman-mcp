from __future__ import annotations

from datetime import UTC, datetime

import pytest

from podman_mcp.domain.entities.image import ImageDetails
from podman_mcp.domain.exceptions import (
    BuildFailedError,
    ConfirmationRequiredError,
    OperationCancelledError,
    OperationTimeoutError,
    PodmanUnavailableError,
    ResourceConflictError,
    ResourceInUseError,
    ResourceNotFoundError,
    ValidationError,
)
from podman_mcp.domain.services.pagination import PaginationService
from podman_mcp.domain.services.redactor import REDACTED, SecretRedactor
from podman_mcp.domain.use_cases.images.build_image import BuildImageUseCase
from podman_mcp.domain.use_cases.images.inspect_image import InspectImageUseCase
from podman_mcp.domain.use_cases.images.list_images import ListImagesUseCase
from podman_mcp.domain.use_cases.images.pull_image import PullImageUseCase
from podman_mcp.domain.use_cases.images.remove_image import RemoveImageUseCase
from tests.fakes.image_fake import FakeImagePort


class _RecordingProgress:
    def __init__(self) -> None:
        self.events: list[tuple[float, float | None, str | None]] = []

    async def report(
        self, progress: float, total: float | None = None, message: str | None = None
    ) -> None:
        self.events.append((progress, total, message))


def _sample_image(tag: str = "postgres:15", id_char: str = "a") -> ImageDetails:
    return ImageDetails(
        id="sha256:" + id_char * 64,
        short_id=id_char * 12,
        repo_tags=(tag,),
        repo_digests=("docker.io/library/postgres@sha256:" + "b" * 64,),
        size_bytes=123_456,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        architecture="amd64",
        os="linux",
        entrypoint=("docker-entrypoint.sh", "token=ghp_abcdefghijklmnopqrstuvwxyz123456"),
        cmd=("postgres", "password=secret"),
        exposed_ports=("5432/tcp",),
        env={"PGDATA": "/var/lib/postgresql/data", "API_SECRET": "top-secret"},
        labels={"maintainer": "team", "auth_token": "tok-123"},
    )


class TestImageUseCases:
    async def test_list_and_inspect_with_redaction(self) -> None:
        port = FakeImagePort(
            images=[_sample_image("postgres:15", "a"), _sample_image("alpine:3.20", "b")]
        )
        page = await ListImagesUseCase(port, PaginationService()).execute(limit=1, offset=0)
        assert page.total == 2
        assert page.returned == 1
        assert page.has_more is True

        details = await InspectImageUseCase(port, SecretRedactor()).execute("postgres:15")
        assert details.env["PGDATA"] == "/var/lib/postgresql/data"
        assert details.env["API_SECRET"] == REDACTED
        assert details.labels["auth_token"] == REDACTED
        assert "ghp_" not in " ".join(details.entrypoint)
        assert "secret" not in " ".join(details.cmd)

    async def test_pull_image_normalizes_and_reports_progress(self) -> None:
        port = FakeImagePort()
        progress = _RecordingProgress()
        result = await PullImageUseCase(port).execute("postgres:15", progress=progress)
        assert result.reference == "postgres:15"
        assert result.normalized_reference == "docker.io/library/postgres:15"
        assert len(progress.events) >= 2

    async def test_build_image_happy_path_conflict_and_sanitized_failure(self) -> None:
        port = FakeImagePort()
        progress = _RecordingProgress()
        uc = BuildImageUseCase(port, SecretRedactor())

        built = await uc.execute(
            tag="app:v1",
            dockerfile="FROM alpine:3.20\nRUN echo ok\n",
            progress=progress,
        )
        assert built.name == "app"
        assert built.tag == "v1"
        assert built.reference == "app:v1"
        assert len(progress.events) >= 2

        with pytest.raises(ResourceConflictError):
            await uc.execute(tag="app:v1", dockerfile="FROM alpine:3.20\n")

        with pytest.raises(ValidationError):
            await uc.execute(tag="app:v2", dockerfile="RUN echo no-from\n")

        failing_port = FakeImagePort(
            build_error=BuildFailedError(
                "failed at /home/alice/build with token=ghp_abcdefghijklmnopqrstuvwxyz123456 "
                + ("x" * 5000)
            )
        )
        with pytest.raises(BuildFailedError) as exc_info:
            await BuildImageUseCase(failing_port, SecretRedactor()).execute(
                tag="bad:v1", dockerfile="FROM alpine:3.20\n"
            )
        assert "/home/alice" not in exc_info.value.message
        assert "ghp_" not in exc_info.value.message
        assert len(exc_info.value.message.encode("utf-8")) <= 4096

    async def test_remove_image_guardrails_and_infra_errors(self) -> None:
        port = FakeImagePort(images=[_sample_image("app:v1")], in_use_images={"app:v1"})
        uc = RemoveImageUseCase(port)

        with pytest.raises(ConfirmationRequiredError):
            await uc.execute("app:v1", confirm=False)

        with pytest.raises(ResourceInUseError):
            await uc.execute("app:v1", confirm=True)

        port.in_use_images.clear()
        await uc.execute("app:v1", confirm=True)
        with pytest.raises(ResourceNotFoundError):
            await uc.execute("app:v1", confirm=True)

        port.set_error(OperationTimeoutError("timeout"))
        with pytest.raises(OperationTimeoutError):
            await PullImageUseCase(port).execute("alpine:3.20")

        port.set_error(OperationCancelledError("cancelled"))
        with pytest.raises(OperationCancelledError):
            await BuildImageUseCase(port, SecretRedactor()).execute(
                tag="c:v1", dockerfile="FROM alpine:3.20\n"
            )

        port.set_error(PodmanUnavailableError("down"))
        with pytest.raises(PodmanUnavailableError):
            await ListImagesUseCase(port, PaginationService()).execute()
