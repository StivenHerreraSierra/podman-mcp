from __future__ import annotations

import asyncio
import contextlib
import io
import struct
import tarfile

from podman_mcp.domain.exceptions import (
    OperationCancelledError,
    OperationTimeoutError,
    PodmanRuntimeError,
    PodmanUnavailableError,
)
from podman_mcp.infrastructure.podman.exceptions import translate_podman_http_error


def _looks_multiplexed(raw: bytes) -> bool:
    if len(raw) < 8:
        return False
    stream_type = raw[0]
    if stream_type not in (0, 1, 2) or raw[1:4] != b"\x00\x00\x00":
        return False
    frame_len = int(struct.unpack(">I", raw[4:8])[0])
    return 8 + frame_len <= len(raw) or frame_len > 0


def demux_podman_stream(raw: bytes, *, max_bytes: int) -> tuple[str, str, bool]:
    """Demux Podman 8-byte multiplexed frames (or raw TTY bytes) with hard byte capping."""
    if not raw:
        return ("", "", False)

    if not _looks_multiplexed(raw):
        truncated = len(raw) > max_bytes
        clipped = raw[:max_bytes]
        return (clipped.decode("utf-8", errors="replace"), "", truncated)

    stdout_parts: list[bytes] = []
    stderr_parts: list[bytes] = []
    collected = 0
    truncated = False
    offset = 0
    total_len = len(raw)

    while offset + 8 <= total_len:
        stream_type = raw[offset]
        if stream_type not in (0, 1, 2) or raw[offset + 1 : offset + 4] != b"\x00\x00\x00":
            # Fallback for unexpected trailing raw text
            remainder = raw[offset:]
            remaining_cap = max_bytes - collected
            if len(remainder) > remaining_cap:
                stdout_parts.append(remainder[:remaining_cap])
                truncated = True
            else:
                stdout_parts.append(remainder)
            break

        (frame_len,) = struct.unpack(">I", raw[offset + 4 : offset + 8])
        offset += 8
        payload = raw[offset : offset + frame_len]
        offset += frame_len

        remaining_cap = max_bytes - collected
        if remaining_cap <= 0:
            truncated = True
            break

        if len(payload) > remaining_cap:
            chunk = payload[:remaining_cap]
            truncated = True
        else:
            chunk = payload

        if stream_type == 2:
            stderr_parts.append(chunk)
        else:
            stdout_parts.append(chunk)
        collected += len(chunk)

        if truncated:
            break

    return (
        b"".join(stdout_parts).decode("utf-8", errors="replace"),
        b"".join(stderr_parts).decode("utf-8", errors="replace"),
        truncated,
    )


def _decode_chunked_body(raw: bytes, *, max_bytes: int) -> tuple[bytes, bool]:
    """Decode HTTP/1.1 chunked transfer-encoded body up to max_bytes + framing headroom."""
    out = bytearray()
    pos = 0
    limit = max_bytes + 8192
    truncated = False
    while pos < len(raw):
        crlf = raw.find(b"\r\n", pos)
        if crlf == -1:
            break
        size_token = raw[pos:crlf].split(b";", 1)[0].strip()
        try:
            chunk_size = int(size_token, 16)
        except ValueError:
            break
        pos = crlf + 2
        if chunk_size == 0:
            break
        chunk = raw[pos : pos + chunk_size]
        pos += chunk_size + 2
        if len(out) + len(chunk) > limit:
            out.extend(chunk[: max(0, limit - len(out))])
            truncated = True
            break
        out.extend(chunk)
    return bytes(out), truncated


async def run_hijacked_exec_stream(
    *,
    socket_path: str,
    api_path: str,
    payload: bytes,
    timeout_seconds: float,
    max_output_bytes: int,
) -> tuple[str, str, bool]:
    """Run hijacked POST /libpod/exec/{id}/start over stdlib asyncio Unix domain socket."""
    writer: asyncio.StreamWriter | None = None
    try:
        async with asyncio.timeout(timeout_seconds):
            try:
                reader, writer = await asyncio.open_unix_connection(socket_path)
            except OSError as exc:
                raise PodmanUnavailableError(
                    "Local rootless Podman service is not running or unreachable."
                ) from exc

            request_head = (
                f"POST {api_path} HTTP/1.1\r\n"
                "Host: d\r\n"
                "Connection: Upgrade\r\n"
                "Upgrade: tcp\r\n"
                "Content-Type: application/json\r\n"
                f"Content-Length: {len(payload)}\r\n"
                "\r\n"
            ).encode("ascii")
            writer.write(request_head + payload)
            await writer.drain()

            raw_header = await reader.readuntil(b"\r\n\r\n")
            header_text = raw_header.decode("iso-8859-1", errors="replace")
            header_lines = header_text.split("\r\n")
            status_line = header_lines[0] if header_lines else ""
            parts = status_line.split(" ", 2)
            try:
                status_code = int(parts[1])
            except (IndexError, ValueError) as exc:
                raise PodmanRuntimeError(
                    "Podman exec endpoint returned invalid HTTP response."
                ) from exc

            headers: dict[str, str] = {}
            for line in header_lines[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip().lower()

            # Read response stream up to bounded buffer (+ framing overhead)
            read_limit = max_output_bytes + 65_536
            body_buf = bytearray()
            hit_read_cap = False
            while True:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                if len(body_buf) + len(chunk) > read_limit:
                    body_buf.extend(chunk[: max(0, read_limit - len(body_buf))])
                    hit_read_cap = True
                    break
                body_buf.extend(chunk)

            raw_body = bytes(body_buf)
            if status_code >= 300:
                raise translate_podman_http_error(
                    status_code,
                    raw_body,
                    resource="container exec",
                    action="exec command",
                )

            chunked_trunc = False
            if "chunked" in headers.get("transfer-encoding", ""):
                raw_body, chunked_trunc = _decode_chunked_body(raw_body, max_bytes=max_output_bytes)

            stdout, stderr, demux_trunc = demux_podman_stream(raw_body, max_bytes=max_output_bytes)
            return stdout, stderr, (demux_trunc or hit_read_cap or chunked_trunc)
    except TimeoutError as exc:
        raise OperationTimeoutError(
            "Container command execution exceeded its configured timeout."
        ) from exc
    except asyncio.CancelledError as exc:
        raise OperationCancelledError(
            "Container command execution was cancelled by the client."
        ) from exc
    finally:
        if writer is not None:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()


def build_inline_dockerfile_tar(content: str) -> bytes:
    """Create an isolated in-memory tar archive containing only 'Dockerfile'."""
    encoded = content.encode("utf-8")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        info = tarfile.TarInfo(name="Dockerfile")
        info.size = len(encoded)
        info.mode = 0o644
        archive.addfile(info, io.BytesIO(encoded))
    return buffer.getvalue()
