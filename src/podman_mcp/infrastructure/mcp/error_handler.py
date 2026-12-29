from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

import pydantic

from podman_mcp.domain.exceptions import DomainError
from podman_mcp.domain.services.redactor import SecretRedactor
from podman_mcp.infrastructure.mcp.schemas.common import ErrorCode, ErrorDetail, ToolError

_RETRYABLE_CODES: frozenset[ErrorCode] = frozenset(
    {
        ErrorCode.PODMAN_UNAVAILABLE,
        ErrorCode.OPERATION_TIMEOUT,
        ErrorCode.RUNTIME_ERROR,
    }
)


def _resolve_error_code(raw_code: str) -> ErrorCode:
    try:
        return ErrorCode(raw_code)
    except ValueError:
        return ErrorCode.RUNTIME_ERROR


def exception_to_tool_error(
    exc: BaseException,
    *,
    redactor: SecretRedactor | None = None,
    logger: logging.Logger | None = None,
) -> ToolError:
    """Convert any exception into a sanitized, strongly-typed ToolError envelope."""
    sanitizer = redactor or SecretRedactor()

    if isinstance(exc, DomainError):
        code = _resolve_error_code(exc.code)
        message = sanitizer.sanitize_error_text(exc.message)
        hint = sanitizer.sanitize_error_text(exc.hint) if exc.hint else None
        if logger is not None:
            logger.warning(
                "tool_domain_error",
                extra={"error_code": code.value, "retryable": code in _RETRYABLE_CODES},
            )
        return ToolError(
            error=ErrorDetail(
                code=code,
                message=message,
                hint=hint,
                retryable=code in _RETRYABLE_CODES,
            )
        )

    if isinstance(exc, pydantic.ValidationError):
        first_errors = []
        for item in exc.errors()[:3]:
            loc = ".".join(str(part) for part in item.get("loc", ()))
            msg = str(item.get("msg", "Invalid value"))
            first_errors.append(f"{loc}: {msg}" if loc else msg)
        summary = "; ".join(first_errors) or "Invalid input parameters."
        return ToolError(
            error=ErrorDetail(
                code=ErrorCode.VALIDATION_ERROR,
                message=sanitizer.sanitize_error_text(f"Invalid tool input: {summary}"),
                hint="Check parameter types, required fields, and allowed ranges, then retry.",
                retryable=False,
            )
        )

    if isinstance(exc, asyncio.CancelledError):
        return ToolError(
            error=ErrorDetail(
                code=ErrorCode.OPERATION_CANCELLED,
                message="Operation was cancelled by the MCP client prior to completion.",
                hint=None,
                retryable=False,
            )
        )

    if logger is not None:
        logger.exception("tool_unexpected_error")
    return ToolError(
        error=ErrorDetail(
            code=ErrorCode.RUNTIME_ERROR,
            message="An unexpected internal error occurred while executing the Podman operation.",
            hint="Check the server stderr logs and local rootless Podman service health.",
            retryable=True,
        )
    )


async def run_with_error_boundary[T](
    operation: Callable[[], Awaitable[T]],
    *,
    redactor: SecretRedactor | None = None,
    logger: logging.Logger | None = None,
) -> T | ToolError:
    """Execute an async tool handler and guarantee no unhandled exceptions escape."""
    try:
        return await operation()
    except BaseException as exc:
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        return exception_to_tool_error(exc, redactor=redactor, logger=logger)
