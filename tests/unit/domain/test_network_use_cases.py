from __future__ import annotations

from datetime import UTC, datetime

import pytest

from podman_mcp.domain.entities.network import NetworkDetails, NetworkSubnet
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
from podman_mcp.domain.use_cases.networks.create_network import CreateNetworkUseCase
from podman_mcp.domain.use_cases.networks.inspect_network import InspectNetworkUseCase
from podman_mcp.domain.use_cases.networks.list_networks import ListNetworksUseCase
from podman_mcp.domain.use_cases.networks.remove_network import RemoveNetworkUseCase
from tests.fakes.network_fake import FakeNetworkPort


class TestNetworkUseCases:
    async def test_create_list_inspect_redaction_and_remove(self) -> None:
        port = FakeNetworkPort(
            networks=[
                NetworkDetails(
                    id="a" * 64,
                    name="existing-net",
                    driver="bridge",
                    subnets=(NetworkSubnet(subnet="10.89.0.0/24", gateway="10.89.0.1"),),
                    internal=False,
                    dns_enabled=True,
                    created_at=datetime(2026, 1, 1, tzinfo=UTC),
                    labels={"auth_token": "secret-tok", "env": "dev"},
                    options={"secret_opt": "hidden"},
                    ipv6_enabled=False,
                )
            ],
            in_use_networks={"existing-net"},
        )
        created = await CreateNetworkUseCase(port).execute("dev-net", internal=True)
        assert created.name == "dev-net"
        assert created.internal is True

        with pytest.raises(ResourceConflictError):
            await CreateNetworkUseCase(port).execute("dev-net")

        page = await ListNetworksUseCase(port, PaginationService()).execute(limit=1, offset=0)
        assert page.total == 2
        assert page.returned == 1

        inspected = await InspectNetworkUseCase(port, SecretRedactor()).execute("existing-net")
        assert inspected.labels["auth_token"] == REDACTED
        assert inspected.options["secret_opt"] == REDACTED

        with pytest.raises(ConfirmationRequiredError):
            await RemoveNetworkUseCase(port).execute("dev-net", confirm=False)

        with pytest.raises(ResourceInUseError):
            await RemoveNetworkUseCase(port).execute("existing-net", confirm=True)

        await RemoveNetworkUseCase(port).execute("dev-net", confirm=True)
        with pytest.raises(ResourceNotFoundError):
            await InspectNetworkUseCase(port, SecretRedactor()).execute("dev-net")

    async def test_validation_and_infra_errors(self) -> None:
        port = FakeNetworkPort()
        with pytest.raises(ValidationError):
            await RemoveNetworkUseCase(port).execute("net?", confirm=True)

        port.set_error(OperationTimeoutError("timeout"))
        with pytest.raises(OperationTimeoutError):
            await CreateNetworkUseCase(port).execute("dev-net")

        port.set_error(PodmanUnavailableError("down"))
        with pytest.raises(PodmanUnavailableError):
            await ListNetworksUseCase(port, PaginationService()).execute()
