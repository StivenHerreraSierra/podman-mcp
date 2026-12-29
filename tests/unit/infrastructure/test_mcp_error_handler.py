from __future__ import annotations

import pydantic
import pytest

from podman_mcp.domain.exceptions import (
    BuildFailedError,
    ConfirmationRequiredError,
    DomainError,
    ImageNotLocalError,
    InvalidResourceStateError,
    OperationCancelledError,
    OperationTimeoutError,
    PodmanRuntimeError,
    PodmanUnavailableError,
    RemoteHostUnsupportedError,
    ResourceConflictError,
    ResourceInUseError,
    ResourceNotFoundError,
    RootlessRequiredError,
    ValidationError,
)
from podman_mcp.infrastructure.mcp.error_handler import exception_to_tool_error
from podman_mcp.infrastructure.mcp.schemas.common import ErrorCode


class _SampleModel(pydantic.BaseModel):
    count: int


class TestMcpErrorHandler:
    @pytest.mark.parametrize(
        ("exc", "expected_code", "expected_retryable"),
        [
            (ValidationError("bad input"), ErrorCode.VALIDATION_ERROR, False),
            (RemoteHostUnsupportedError("remote"), ErrorCode.REMOTE_HOST_UNSUPPORTED, False),
            (RootlessRequiredError("rootful"), ErrorCode.ROOTLESS_REQUIRED, False),
            (ConfirmationRequiredError("confirm"), ErrorCode.CONFIRMATION_REQUIRED, False),
            (ResourceNotFoundError("not found"), ErrorCode.RESOURCE_NOT_FOUND, False),
            (ImageNotLocalError("not local"), ErrorCode.IMAGE_NOT_LOCAL, False),
            (ResourceConflictError("exists"), ErrorCode.RESOURCE_CONFLICT, False),
            (ResourceInUseError("in use"), ErrorCode.RESOURCE_IN_USE, False),
            (InvalidResourceStateError("bad state"), ErrorCode.INVALID_STATE, False),
            (BuildFailedError("build failed"), ErrorCode.BUILD_FAILED, False),
            (PodmanUnavailableError("down"), ErrorCode.PODMAN_UNAVAILABLE, True),
            (OperationTimeoutError("timed out"), ErrorCode.OPERATION_TIMEOUT, True),
            (OperationCancelledError("cancelled"), ErrorCode.OPERATION_CANCELLED, False),
            (PodmanRuntimeError("runtime"), ErrorCode.RUNTIME_ERROR, True),
        ],
    )
    def test_maps_all_14_domain_errors(
        self, exc: DomainError, expected_code: ErrorCode, expected_retryable: bool
    ) -> None:
        result = exception_to_tool_error(exc)
        assert result.ok is False
        assert result.error.code == expected_code
        assert result.error.retryable is expected_retryable

    def test_maps_pydantic_validation_error_without_host_paths_or_tracebacks(self) -> None:
        with pytest.raises(pydantic.ValidationError) as exc_info:
            _SampleModel.model_validate({"count": "not-an-int"})

        result = exception_to_tool_error(exc_info.value)
        assert result.ok is False
        assert result.error.code == ErrorCode.VALIDATION_ERROR
        assert result.error.retryable is False
        assert "Traceback" not in result.error.message

    def test_sanitizes_host_paths_and_secrets_in_errors(self) -> None:
        exc = PodmanRuntimeError(
            "Failed at /home/alice/project with token=ghp_1234567890abcdefghijklmnop"
        )
        result = exception_to_tool_error(exc)
        assert "/home/alice" not in result.error.message
        assert "ghp_1234567890abcdefghijklmnop" not in result.error.message

    def test_unexpected_exception_never_exposes_traceback_or_internal_details(self) -> None:
        exc = RuntimeError("internal crash at /home/bob/secret.py line 42")
        result = exception_to_tool_error(exc)
        assert result.ok is False
        assert result.error.code == ErrorCode.RUNTIME_ERROR
        assert result.error.retryable is True
        assert "/home/bob" not in result.error.message
        assert "Traceback" not in result.error.message
