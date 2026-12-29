from __future__ import annotations

import logging
from typing import Protocol


class _ProgressCapableContext(Protocol):
    async def report_progress(
        self,
        progress: float,
        total: float | None = None,
        message: str | None = None,
    ) -> None: ...


class McpProgressReporter:
    """Adapter forwarding domain ProgressReporter events to MCP Context.report_progress."""

    def __init__(
        self,
        ctx: _ProgressCapableContext | None,
        *,
        logger: logging.Logger | None = None,
    ) -> None:
        self._ctx = ctx
        self._logger = logger

    async def report(
        self,
        progress: float,
        total: float | None = None,
        message: str | None = None,
    ) -> None:
        if self._ctx is None:
            return
        try:
            await self._ctx.report_progress(progress, total, message)
        except Exception:
            if self._logger is not None:
                self._logger.debug("mcp_progress_report_skipped", exc_info=True)
