from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from podman_mcp.domain.entities.image import ImageDetails, ImageSummary
from podman_mcp.domain.entities.pagination import Page
from podman_mcp.infrastructure.mcp.schemas.common import PaginationSchema


class ImageSummarySchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Full image identifier.")
    short_id: str = Field(description="Short 12-character image identifier.")
    repo_tags: list[str] = Field(description="Repository:tag references.")
    size_bytes: int = Field(description="Image size in bytes.")
    created_at: str = Field(description="UTC ISO-8601 creation timestamp.")

    @classmethod
    def from_domain(cls, summary: ImageSummary) -> ImageSummarySchema:
        return cls(
            id=summary.id,
            short_id=summary.short_id,
            repo_tags=list(summary.repo_tags),
            size_bytes=summary.size_bytes,
            created_at=summary.created_at.isoformat(),
        )


class ListImagesData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    images: list[ImageSummarySchema] = Field(description="Paginated list of local images.")
    pagination: PaginationSchema = Field(description="Pagination metadata.")

    @classmethod
    def from_page(cls, page: Page[ImageSummary]) -> ListImagesData:
        return cls(
            images=[ImageSummarySchema.from_domain(img) for img in page.items],
            pagination=PaginationSchema(
                total=page.total,
                limit=page.limit,
                offset=page.offset,
                returned=page.returned,
                has_more=page.has_more,
                next_offset=page.next_offset,
            ),
        )


class ImageDetailsSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Full image identifier.")
    short_id: str = Field(description="Short 12-character image identifier.")
    repo_tags: list[str] = Field(description="Associated repository:tag references.")
    repo_digests: list[str] = Field(description="Associated content digests.")
    size_bytes: int = Field(description="Image size in bytes.")
    created_at: str = Field(description="UTC ISO-8601 creation timestamp.")
    architecture: str = Field(description="Target CPU architecture.")
    os: str = Field(description="Target operating system.")
    entrypoint: list[str] = Field(description="Redacted image default entrypoint.")
    cmd: list[str] = Field(description="Redacted image default command.")
    exposed_ports: list[str] = Field(description="Exposed container ports.")
    env: dict[str, str] = Field(description="Redacted default environment variables.")
    labels: dict[str, str] = Field(description="Redacted image labels.")

    @classmethod
    def from_domain(cls, details: ImageDetails) -> ImageDetailsSchema:
        return cls(
            id=details.id,
            short_id=details.short_id,
            repo_tags=list(details.repo_tags),
            repo_digests=list(details.repo_digests),
            size_bytes=details.size_bytes,
            created_at=details.created_at.isoformat(),
            architecture=details.architecture,
            os=details.os,
            entrypoint=list(details.entrypoint),
            cmd=list(details.cmd),
            exposed_ports=list(details.exposed_ports),
            env=dict(details.env),
            labels=dict(details.labels),
        )


class PullImageData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Pulled image identifier.")
    short_id: str = Field(description="Short 12-character image identifier.")
    reference: str = Field(description="Caller-requested image reference.")
    normalized_reference: str = Field(description="Fully qualified registry reference pulled.")


class BuildImageData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Built image identifier.")
    short_id: str = Field(description="Short 12-character image identifier.")
    name: str = Field(description="Image repository name.")
    tag: str = Field(description="Image tag.")
    reference: str = Field(description="Combined 'name:tag' reference.")


class RemoveImageData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    image: str = Field(description="Removed image identifier or reference.")
    removed: bool = Field(default=True, description="Confirmation that removal succeeded.")
