from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from podman_mcp.domain.entities.network import NetworkDetails, NetworkSubnet, NetworkSummary
from podman_mcp.domain.entities.pagination import Page
from podman_mcp.infrastructure.mcp.schemas.common import PaginationSchema


class NetworkSubnetSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subnet: str = Field(description="CIDR subnet block.")
    gateway: str | None = Field(default=None, description="Configured gateway IP address.")

    @classmethod
    def from_domain(cls, subnet: NetworkSubnet) -> NetworkSubnetSchema:
        return cls(subnet=subnet.subnet, gateway=subnet.gateway)


class NetworkSummarySchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Network identifier.")
    name: str = Field(description="Unique local Podman network name.")
    driver: str = Field(description="Network driver name.")
    subnets: list[NetworkSubnetSchema] = Field(description="Configured subnets.")
    internal: bool = Field(description="Whether network is isolated from external traffic.")
    dns_enabled: bool = Field(description="Whether container DNS resolution is enabled.")
    created_at: str | None = Field(default=None, description="UTC ISO-8601 creation timestamp.")

    @classmethod
    def from_domain(cls, summary: NetworkSummary) -> NetworkSummarySchema:
        return cls(
            id=summary.id,
            name=summary.name,
            driver=summary.driver,
            subnets=[NetworkSubnetSchema.from_domain(s) for s in summary.subnets],
            internal=summary.internal,
            dns_enabled=summary.dns_enabled,
            created_at=summary.created_at.isoformat() if summary.created_at else None,
        )


class ListNetworksData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    networks: list[NetworkSummarySchema] = Field(description="Paginated list of local networks.")
    pagination: PaginationSchema = Field(description="Pagination metadata.")

    @classmethod
    def from_page(cls, page: Page[NetworkSummary]) -> ListNetworksData:
        return cls(
            networks=[NetworkSummarySchema.from_domain(n) for n in page.items],
            pagination=PaginationSchema(
                total=page.total,
                limit=page.limit,
                offset=page.offset,
                returned=page.returned,
                has_more=page.has_more,
                next_offset=page.next_offset,
            ),
        )


class NetworkDetailsSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Network identifier.")
    name: str = Field(description="Unique local Podman network name.")
    driver: str = Field(description="Network driver name.")
    subnets: list[NetworkSubnetSchema] = Field(description="Configured subnets.")
    internal: bool = Field(description="Whether network is isolated from external traffic.")
    dns_enabled: bool = Field(description="Whether container DNS resolution is enabled.")
    created_at: str | None = Field(default=None, description="UTC ISO-8601 creation timestamp.")
    labels: dict[str, str] = Field(description="Redacted network labels.")
    options: dict[str, str] = Field(description="Redacted network driver options.")
    ipv6_enabled: bool = Field(description="Whether IPv6 is enabled on this network.")

    @classmethod
    def from_domain(cls, details: NetworkDetails) -> NetworkDetailsSchema:
        return cls(
            id=details.id,
            name=details.name,
            driver=details.driver,
            subnets=[NetworkSubnetSchema.from_domain(s) for s in details.subnets],
            internal=details.internal,
            dns_enabled=details.dns_enabled,
            created_at=details.created_at.isoformat() if details.created_at else None,
            labels=dict(details.labels),
            options=dict(details.options),
            ipv6_enabled=details.ipv6_enabled,
        )


class CreateNetworkData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Created network identifier.")
    name: str = Field(description="Created network name.")
    driver: str = Field(description="Network driver name.")
    internal: bool = Field(description="Whether network is isolated from external traffic.")


class RemoveNetworkData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    network: str = Field(description="Removed network identifier or name.")
    removed: bool = Field(default=True, description="Confirmation that removal succeeded.")
