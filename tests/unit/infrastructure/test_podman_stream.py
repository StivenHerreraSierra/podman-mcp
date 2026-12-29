from __future__ import annotations

import asyncio
import io
import struct
import tarfile
import tempfile
from pathlib import Path

import pytest

from podman_mcp.domain.exceptions import OperationTimeoutError
from podman_mcp.infrastructure.podman.stream import (
    build_inline_dockerfile_tar,
    demux_podman_stream,
    run_hijacked_exec_stream,
)


def _frame(stream_type: int, data: bytes) -> bytes:
    return struct.pack(">BxxxI", stream_type, len(data)) + data


class TestPodmanStreamDemuxer:
    def test_demuxes_multiplexed_stdout_and_stderr_frames(self) -> None:
        raw = _frame(1, b"hello\n") + _frame(2, b"warn\n") + _frame(1, b"world\n")
        stdout, stderr, truncated = demux_podman_stream(raw, max_bytes=1024)
        assert stdout == "hello\nworld\n"
        assert stderr == "warn\n"
        assert truncated is False

    def test_handles_raw_tty_stream_without_headers(self) -> None:
        raw = b"plain tty output\nline 2\n"
        stdout, stderr, truncated = demux_podman_stream(raw, max_bytes=1024)
        assert stdout == "plain tty output\nline 2\n"
        assert stderr == ""
        assert truncated is False

    def test_enforces_hard_byte_cap_truncation(self) -> None:
        raw = _frame(1, b"a" * 50) + _frame(2, b"b" * 50)
        stdout, stderr, truncated = demux_podman_stream(raw, max_bytes=60)
        assert truncated is True
        assert len(stdout.encode("utf-8")) + len(stderr.encode("utf-8")) <= 60


class TestHijackedExecUnixStream:
    async def test_reads_hijacked_multiplexed_response_over_uds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sock_path = str(Path(tmp) / "fake_podman.sock")

            async def handle_client(
                reader: asyncio.StreamReader, writer: asyncio.StreamWriter
            ) -> None:
                await reader.readuntil(b"\r\n\r\n")
                # Read body
                await reader.read(1024)
                body = _frame(1, b"hello exec\n") + _frame(2, b"err line\n")
                writer.write(
                    b"HTTP/1.1 200 OK\r\nContent-Type: application/vnd.docker.raw-stream\r\n\r\n"
                )
                writer.write(body)
                await writer.drain()
                writer.close()
                await writer.wait_closed()

            server = await asyncio.start_unix_server(handle_client, path=sock_path)
            try:
                stdout, stderr, truncated = await run_hijacked_exec_stream(
                    socket_path=sock_path,
                    api_path="/v5.0.0/libpod/exec/exec123/start",
                    payload=b'{"Detach":false,"Tty":false}',
                    timeout_seconds=5.0,
                    max_output_bytes=4096,
                )
                assert stdout == "hello exec\n"
                assert stderr == "err line\n"
                assert truncated is False
            finally:
                server.close()
                await server.wait_closed()

    async def test_enforces_exec_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sock_path = str(Path(tmp) / "slow_podman.sock")

            async def slow_client(
                reader: asyncio.StreamReader, writer: asyncio.StreamWriter
            ) -> None:
                await reader.readuntil(b"\r\n\r\n")
                await asyncio.sleep(2.0)
                writer.close()

            server = await asyncio.start_unix_server(slow_client, path=sock_path)
            try:
                with pytest.raises(OperationTimeoutError):
                    await run_hijacked_exec_stream(
                        socket_path=sock_path,
                        api_path="/v5.0.0/libpod/exec/slow/start",
                        payload=b'{"Detach":false,"Tty":false}',
                        timeout_seconds=0.1,
                        max_output_bytes=4096,
                    )
            finally:
                server.close()
                await server.wait_closed()


class TestInlineDockerfileTarBuilder:
    def test_builds_single_entry_in_memory_tar_archive(self) -> None:
        dockerfile_text = "FROM alpine:3.20\nRUN echo 'hello'\n"
        tar_bytes = build_inline_dockerfile_tar(dockerfile_text)

        with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:") as archive:
            members = archive.getmembers()
            assert len(members) == 1
            assert members[0].name == "Dockerfile"
            extracted = archive.extractfile(members[0])
            assert extracted is not None
            assert extracted.read().decode("utf-8") == dockerfile_text
