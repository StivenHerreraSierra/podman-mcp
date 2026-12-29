from __future__ import annotations

from dataclasses import dataclass

from podman_mcp.infrastructure.mcp.progress import McpProgressReporter


@dataclass
class _StubContext:
    calls: list[tuple[float, float | None, str | None]]
    error: Exception | None = None

    async def report_progress(
        self, progress: float, total: float | None = None, message: str | None = None
    ) -> None:
        if self.error is not None:
            raise self.error
        self.calls.append((progress, total, message))


class TestMcpProgressReporter:
    async def test_forwards_progress_to_mcp_context(self) -> None:
        ctx = _StubContext(calls=[])
        reporter = McpProgressReporter(ctx)

        await reporter.report(50.0, 100.0, "Downloading layer")
        assert ctx.calls == [(50.0, 100.0, "Downloading layer")]

    async def test_noop_when_context_is_none(self) -> None:
        reporter = McpProgressReporter(None)
        await reporter.report(10.0, 100.0, "Starting")

    async def test_isolates_missing_request_context_or_reporting_errors(self) -> None:
        missing_token_ctx = _StubContext(
            calls=[], error=ValueError("Context is not available outside of a request")
        )
        reporter = McpProgressReporter(missing_token_ctx)
        # Must not raise
        await reporter.report(1.0, 10.0, "Pulling")

        broken_ctx = _StubContext(calls=[], error=RuntimeError("transport closed"))
        broken_reporter = McpProgressReporter(broken_ctx)
        await broken_reporter.report(2.0, 10.0, "Building")
