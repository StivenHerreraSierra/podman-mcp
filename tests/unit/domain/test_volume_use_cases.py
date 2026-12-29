from __future__ import annotations

from datetime import UTC, datetime

import pytest

from podman_mcp.domain.entities.volume import VolumeDetails
from podman_mcp.domain.exceptions import (
    ConfirmationRequiredError,
    OperationTimeoutError,
    PodmanUnavailableError,
    ResourceConflictError,
    ResourceInUseError,
    ResourceNotFoundError,
    ValidationError,
)
from podman_mcp.domain.services.pagination import PaginationService
from podman_mcp.domain.services.redactor import REDACTED, SecretRedactor
from podman_mcp.domain.use_cases.volumes.create_volume import CreateVolumeUseCase
from podman_mcp.domain.use_cases.volumes.inspect_volume import InspectVolumeUseCase
from podman_mcp.domain.use_cases.volumes.list_volumes import ListVolumesUseCase
from podman_mcp.domain.use_cases.volumes.remove_volume import RemoveVolumeUseCase
from tests.fakes.volume_fake import FakeVolumePort


class TestVolumeUseCases:
    async def test_create_list_inspect_redaction_and_remove(self) -> None:
        port = FakeVolumePort(
            volumes=[
                VolumeDetails(
                    name="existing",
                    driver="local",
                    scope="local",
                    anonymous=False,
                    labels={"env": "dev", "api_secret": "shh"},
                    options={"device": "/home/alice/secret", "password": "pw"},
                    created_at=datetime(2026, 1, 1, tzinfo=UTC),
                )
            ],
            in_use_volumes={"existing"},
        )
        created = await CreateVolumeUseCase(port).execute("pg_data", labels={"env": "dev"})
        assert created.name == "pg_data"

        with pytest.raises(ResourceConflictError):
            await CreateVolumeUseCase(port).execute("pg_data")

        page = await ListVolumesUseCase(port, PaginationService()).execute(limit=1, offset=0)
        assert page.total == 2
        assert page.returned == 1

        inspected = await InspectVolumeUseCase(port, SecretRedactor()).execute("existing")
        assert inspected.labels["api_secret"] == REDACTED
        assert inspected.options["password"] == REDACTED
        assert "/home/alice" not in inspected.options["device"]

        with pytest.raises(ConfirmationRequiredError):
            await RemoveVolumeUseCase(port).execute("pg_data", confirm=False)

        with pytest.raises(ResourceInUseError):
            await RemoveVolumeUseCase(port).execute("existing", confirm=True)

        await RemoveVolumeUseCase(port).execute("pg_data", confirm=True)
        with pytest.raises(ResourceNotFoundError):
            await InspectVolumeUseCase(port, SecretRedactor()).execute("pg_data")

    async def test_validation_and_infra_errors(self) -> None:
        port = FakeVolumePort()
        with pytest.raises(ValidationError):
            await RemoveVolumeUseCase(port).execute("data*", confirm=True)

        port.set_error(OperationTimeoutError("timeout"))
        with pytest.raises(OperationTimeoutError):
            await CreateVolumeUseCase(port).execute("pg_data")

        port.set_error(PodmanUnavailableError("down"))
        with pytest.raises(PodmanUnavailableError):
            await ListVolumesUseCase(port, PaginationService()).execute()
