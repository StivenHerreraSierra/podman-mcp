from __future__ import annotations

from typing import Protocol


class ProgressReporter(Protocol):
    """Domain port for emitting progress notifications during long-running operations."""

    async def report(
        self,
        progress: float,
        total: float | None = None,
        message: str | None = None,
    ) -> None: ...


class NoOpProgressReporter:
    """Default no-op progress reporter used when progress tracking is unavailable."""

    async def report(
        self,
        progress: float,
        total: float | None = None,
        message: str | None = None,
    ) -> None:
        return None
