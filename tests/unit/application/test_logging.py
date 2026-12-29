from __future__ import annotations

import io
import json
import logging
import sys

import pytest

from podman_mcp.application.logging import configure_logging


class TestStructuredStderrLogging:
    def test_writes_structured_json_exclusively_to_stderr(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        # Attach a stray stdout handler to root logger to verify configure_logging removes it.
        root = logging.getLogger()
        stdout_handler = logging.StreamHandler(sys.stdout)
        root.addHandler(stdout_handler)
        try:
            logger = configure_logging("INFO")
            logger.info("server_started", extra={"event": "startup", "tool_count": 22})

            captured = capsys.readouterr()
            assert captured.out == ""
            assert captured.err.strip() != ""
            payload = json.loads(captured.err.strip().splitlines()[-1])
            assert payload["level"] == "INFO"
            assert payload["message"] == "server_started"
            assert payload["event"] == "startup"
            assert payload["tool_count"] == 22
            assert "timestamp" in payload
        finally:
            root.removeHandler(stdout_handler)

    def test_custom_stream_still_never_touches_stdout(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        buf = io.StringIO()
        logger = configure_logging("DEBUG", stream=buf)
        logger.debug("debug_event")

        captured = capsys.readouterr()
        assert captured.out == ""
        parsed = json.loads(buf.getvalue().strip())
        assert parsed["level"] == "DEBUG"
        assert parsed["message"] == "debug_event"
