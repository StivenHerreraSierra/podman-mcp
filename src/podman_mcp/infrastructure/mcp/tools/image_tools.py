from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from mcp.server.mcpserver import Context, MCPServer

from podman_mcp.domain.services.redactor import SecretRedactor
from podman_mcp.domain.use_cases.images.build_image import BuildImageUseCase
from podman_mcp.domain.use_cases.images.inspect_image import InspectImageUseCase
from podman_mcp.domain.use_cases.images.list_images import ListImagesUseCase
from podman_mcp.domain.use_cases.images.pull_image import PullImageUseCase
from podman_mcp.domain.use_cases.images.remove_image import RemoveImageUseCase
from podman_mcp.infrastructure.mcp.error_handler import run_with_error_boundary
from podman_mcp.infrastructure.mcp.progress import McpProgressReporter
from podman_mcp.infrastructure.mcp.schemas.common import ToolError, ToolSuccess
from podman_mcp.infrastructure.mcp.schemas.images import (
    BuildImageData,
    ImageDetailsSchema,
    ListImagesData,
    PullImageData,
    RemoveImageData,
)


@dataclass(frozen=True, slots=True)
class ImageToolDeps:
    list_images: ListImagesUseCase
    inspect_image: InspectImageUseCase
    pull_image: PullImageUseCase
    build_image: BuildImageUseCase
    remove_image: RemoveImageUseCase


def register_image_tools(
    server: MCPServer,
    deps: ImageToolDeps,
    *,
    redactor: SecretRedactor,
    logger: logging.Logger | None = None,
) -> None:
    """Register all 5 image management MCP tools on the given MCPServer instance."""

    @server.tool(
        name="list_images",
        description="List local Podman images with bounded pagination.",
    )
    async def list_images(
        limit: int | None = None,
        offset: int = 0,
    ) -> ToolSuccess[ListImagesData] | ToolError:
        async def _op() -> ToolSuccess[ListImagesData]:
            page = await deps.list_images.execute(limit=limit, offset=offset)
            return ToolSuccess(
                message=f"Returned {page.returned} of {page.total} local images.",
                data=ListImagesData.from_page(page),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="inspect_image",
        description=(
            "Inspect detailed metadata for a local image by exact reference or ID, "
            "with sensitive fields redacted."
        ),
    )
    async def inspect_image(
        image: str,
    ) -> ToolSuccess[ImageDetailsSchema] | ToolError:
        async def _op() -> ToolSuccess[ImageDetailsSchema]:
            details = await deps.inspect_image.execute(image)
            return ToolSuccess(
                message=f"Inspected image '{image}'.",
                data=ImageDetailsSchema.from_domain(details),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="pull_image",
        description=(
            "Pull an image from Docker Hub (default for unqualified references) or another "
            "public OCI registry by exact image reference. Emits progress notifications when "
            "supported by the client."
        ),
    )
    async def pull_image(
        reference: str,
        ctx: Context[Any, Any] | None = None,
    ) -> ToolSuccess[PullImageData] | ToolError:
        async def _op() -> ToolSuccess[PullImageData]:
            progress = McpProgressReporter(ctx, logger=logger)
            result = await deps.pull_image.execute(reference, progress=progress)
            return ToolSuccess(
                message=f"Pulled image '{result.normalized_reference}'.",
                data=PullImageData(
                    id=result.id,
                    short_id=result.short_id,
                    reference=result.reference,
                    normalized_reference=result.normalized_reference,
                ),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="build_image",
        description=(
            "Build a local image from inline Dockerfile content using an isolated in-memory "
            "ephemeral build context (no host filesystem access) and a unique target 'name:tag'. "
            "Emits progress notifications when supported by the client."
        ),
    )
    async def build_image(
        tag: str,
        dockerfile: str,
        no_cache: bool = False,
        ctx: Context[Any, Any] | None = None,
    ) -> ToolSuccess[BuildImageData] | ToolError:
        async def _op() -> ToolSuccess[BuildImageData]:
            progress = McpProgressReporter(ctx, logger=logger)
            result = await deps.build_image.execute(
                tag=tag,
                dockerfile=dockerfile,
                no_cache=no_cache,
                progress=progress,
            )
            return ToolSuccess(
                message=f"Built image '{result.reference}'.",
                data=BuildImageData(
                    id=result.id,
                    short_id=result.short_id,
                    name=result.name,
                    tag=result.tag,
                    reference=result.reference,
                ),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)

    @server.tool(
        name="remove_image",
        description=(
            "Remove an unused local image by exact reference or ID. Refuses deletion if "
            "referenced by any container. Requires explicit confirm=true."
        ),
    )
    async def remove_image(
        image: str,
        confirm: bool = False,
    ) -> ToolSuccess[RemoveImageData] | ToolError:
        async def _op() -> ToolSuccess[RemoveImageData]:
            removed_ref = await deps.remove_image.execute(image, confirm=confirm)
            return ToolSuccess(
                message=f"Image '{removed_ref}' removed.",
                data=RemoveImageData(image=removed_ref, removed=True),
            )

        return await run_with_error_boundary(_op, redactor=redactor, logger=logger)
