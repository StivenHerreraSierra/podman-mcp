from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    REMOTE_HOST_UNSUPPORTED = "REMOTE_HOST_UNSUPPORTED"
    ROOTLESS_REQUIRED = "ROOTLESS_REQUIRED"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    IMAGE_NOT_LOCAL = "IMAGE_NOT_LOCAL"
    RESOURCE_CONFLICT = "RESOURCE_CONFLICT"
    RESOURCE_IN_USE = "RESOURCE_IN_USE"
    INVALID_STATE = "INVALID_STATE"
    BUILD_FAILED = "BUILD_FAILED"
    PODMAN_UNAVAILABLE = "PODMAN_UNAVAILABLE"
    OPERATION_TIMEOUT = "OPERATION_TIMEOUT"
    OPERATION_CANCELLED = "OPERATION_CANCELLED"
    RUNTIME_ERROR = "RUNTIME_ERROR"


class ErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: ErrorCode = Field(description="Stable machine-readable error code.")
    message: str = Field(description="Clear sanitized English error description.")
    hint: str | None = Field(
        default=None, description="Actionable remediation guidance for the caller."
    )
    retryable: bool = Field(description="Whether retrying the operation later may succeed.")


class ToolError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: Literal[False] = Field(default=False, description="Discriminator indicating failure.")
    error: ErrorDetail = Field(description="Structured error details.")


class ToolSuccess[T](BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: Literal[True] = Field(default=True, description="Discriminator indicating success.")
    message: str = Field(description="Concise human-readable confirmation message.")
    data: T = Field(description="Typed operation result payload.")


class PaginationSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int = Field(description="Total number of matching items before pagination.")
    limit: int = Field(description="Applied page size limit.")
    offset: int = Field(description="Applied starting offset.")
    returned: int = Field(description="Number of items returned in this page.")
    has_more: bool = Field(description="True when additional items remain beyond this page.")
    next_offset: int | None = Field(
        default=None, description="Next offset to request if has_more is true."
    )


class PortMappingInput(BaseModel):
    """Port publishing specification (range/protocol/IP checks run in domain)."""

    model_config = ConfigDict(extra="forbid")

    container_port: int = Field(description="Exposed container port (1-65535).")
    host_port: int = Field(description="Published host port (1-65535).")
    protocol: str = Field(default="tcp", description="Transport protocol ('tcp' or 'udp').")
    host_ip: str = Field(default="127.0.0.1", description="Host IPv4/IPv6 bind address literal.")


class VolumeMountInput(BaseModel):
    """Named Podman volume mount specification."""

    model_config = ConfigDict(extra="forbid")

    volume_name: str = Field(description="Exact named local Podman volume name.")
    target_path: str = Field(description="Absolute container mount target path.")
    read_only: bool = Field(default=False, description="Mount the volume read-only when true.")
