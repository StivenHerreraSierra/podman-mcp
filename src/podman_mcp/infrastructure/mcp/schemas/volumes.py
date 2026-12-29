from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from podman_mcp.domain.entities.pagination import Page
from podman_mcp.domain.entities.volume import VolumeDetails, VolumeSummary
from podman_mcp.infrastructure.mcp.schemas.common import PaginationSchema


class VolumeSummarySchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Unique local Podman volume name.")
    driver: str = Field(description="Volume driver name.")
    scope: str = Field(description="Volume scope.")
    anonymous: bool = Field(description="Whether the volume is anonymous.")
    created_at: str | None = Field(default=None, description="UTC ISO-8601 creation timestamp.")

    @classmethod
    def from_domain(cls, summary: VolumeSummary) -> VolumeSummarySchema:
        return cls(
            name=summary.name,
            driver=summary.driver,
            scope=summary.scope,
            anonymous=summary.anonymous,
            created_at=summary.created_at.isoformat() if summary.created_at else None,
        )


class ListVolumesData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    volumes: list[VolumeSummarySchema] = Field(description="Paginated list of local volumes.")
    pagination: PaginationSchema = Field(description="Pagination metadata.")

    @classmethod
    def from_page(cls, page: Page[VolumeSummary]) -> ListVolumesData:
        return cls(
            volumes=[VolumeSummarySchema.from_domain(v) for v in page.items],
            pagination=PaginationSchema(
                total=page.total,
                limit=page.limit,
                offset=page.offset,
                returned=page.returned,
                has_more=page.has_more,
                next_offset=page.next_offset,
            ),
        )


class VolumeDetailsSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Unique local Podman volume name.")
    driver: str = Field(description="Volume driver name.")
    scope: str = Field(description="Volume scope.")
    anonymous: bool = Field(description="Whether the volume is anonymous.")
    labels: dict[str, str] = Field(description="Redacted volume labels.")
    options: dict[str, str] = Field(description="Redacted volume driver options.")
    created_at: str | None = Field(default=None, description="UTC ISO-8601 creation timestamp.")

    @classmethod
    def from_domain(cls, details: VolumeDetails) -> VolumeDetailsSchema:
        return cls(
            name=details.name,
            driver=details.driver,
            scope=details.scope,
            anonymous=details.anonymous,
            labels=dict(details.labels),
            options=dict(details.options),
            created_at=details.created_at.isoformat() if details.created_at else None,
        )


class CreateVolumeData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Created volume name.")
    driver: str = Field(description="Volume driver name.")
    created_at: str | None = Field(default=None, description="UTC ISO-8601 creation timestamp.")


class RemoveVolumeData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Removed volume name.")
    removed: bool = Field(default=True, description="Confirmation that removal succeeded.")
