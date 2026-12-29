from __future__ import annotations

import asyncio
import contextlib
import sys

from podman_mcp.application.config import load_config
from podman_mcp.application.container import build_application
from podman_mcp.application.logging import configure_logging
from podman_mcp.domain.exceptions import DomainError


def main() -> int:
    """CLI entrypoint for `podman-mcp` over stdio JSON-RPC transport."""
    try:
        config = load_config()
    except DomainError as exc:
        logger = configure_logging("ERROR")
        logger.error(
            "startup_configuration_error",
            extra={
                "error_code": exc.code,
                "error_message": exc.message,
                "hint": exc.hint,
            },
        )
        return 1

    logger = configure_logging(config.log_level)
    app = build_application(config, logger=logger)
    logger.info(
        "podman_mcp_starting",
        extra={"api_version": config.api_version, "transport": "streamable-http"},
    )
    try:
        app.server.run(transport="streamable-http")
    except KeyboardInterrupt:
        logger.info("podman_mcp_stopped_by_interrupt")
    finally:
        with contextlib.suppress(RuntimeError):
            asyncio.run(app.aclose())
    return 0


def _cli() -> None:
    sys.exit(main())


if __name__ == "__main__":
    _cli()
