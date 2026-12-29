from __future__ import annotations


class DomainError(Exception):
    """Base domain exception carrying a stable machine-readable error code."""

    default_code: str = "RUNTIME_ERROR"
    default_hint: str | None = None

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        hint: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code: str = code or self.default_code
        self.message: str = message
        self.hint: str | None = hint if hint is not None else self.default_hint


class ValidationError(DomainError):
    default_code = "VALIDATION_ERROR"
    default_hint = "Verify the input format, allowed characters, and value range, then retry."


class RemoteHostUnsupportedError(DomainError):
    default_code = "REMOTE_HOST_UNSUPPORTED"
    default_hint = "Only local rootless Podman operations are supported; remove remote host URIs."


class RootlessRequiredError(DomainError):
    default_code = "ROOTLESS_REQUIRED"
    default_hint = "Connect to the local rootless user Podman socket as a non-root user."


class ConfirmationRequiredError(DomainError):
    default_code = "CONFIRMATION_REQUIRED"
    default_hint = (
        "Retry this destructive operation with confirm=true after verifying the exact target."
    )


class ResourceNotFoundError(DomainError):
    default_code = "RESOURCE_NOT_FOUND"
    default_hint = "List existing local resources to verify the exact name or identifier."


class ImageNotLocalError(DomainError):
    default_code = "IMAGE_NOT_LOCAL"
    default_hint = (
        "Pull the image first using pull_image or build it using build_image before creating "
        "the container."
    )


class ResourceConflictError(DomainError):
    default_code = "RESOURCE_CONFLICT"
    default_hint = "Choose a unique resource name or tag, or remove the existing resource first."


class ResourceInUseError(DomainError):
    default_code = "RESOURCE_IN_USE"
    default_hint = "Stop and remove any containers referencing this resource first."


class InvalidResourceStateError(DomainError):
    default_code = "INVALID_STATE"
    default_hint = "Transition the container to the required lifecycle state before retrying."


class BuildFailedError(DomainError):
    default_code = "BUILD_FAILED"
    default_hint = "Review the Dockerfile syntax and build instructions, then retry."


class PodmanUnavailableError(DomainError):
    default_code = "PODMAN_UNAVAILABLE"
    default_hint = (
        "Verify the local rootless Podman socket is active "
        "(e.g., 'systemctl --user status podman.socket')."
    )


class OperationTimeoutError(DomainError):
    default_code = "OPERATION_TIMEOUT"
    default_hint = "Retry the operation or increase the configured operation timeout."


class OperationCancelledError(DomainError):
    default_code = "OPERATION_CANCELLED"
    default_hint = "The operation was cancelled by the client before completion."


class PodmanRuntimeError(DomainError):
    default_code = "RUNTIME_ERROR"
    default_hint = "Check the local rootless Podman service health and retry."
