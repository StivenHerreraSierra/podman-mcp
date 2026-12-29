# Podman MCP Server v0

A local **rootless** Model Context Protocol (MCP) server exposing 22 strongly-typed English tools for managing Podman containers, images, volumes, and networks over the Podman Libpod REST API v5 Unix domain socket.

## Key Guarantees

- **Rootless & Local Only**: Verifies non-root UID, local Unix socket ownership, and Podman `/libpod/info` `host.security.rootless == true`. Rejects remote host URIs (`ssh://`, `tcp://`, `http://`, `https://`) and rootful sockets.
- **Zero CLI / Shell Execution**: Communicates exclusively over the local Unix domain socket using `httpx.AsyncClient` and Python stdlib `asyncio.open_unix_connection` (for hijacked non-interactive exec). Zero `subprocess` or `shell=True`.
- **Hexagonal Architecture**: Strict three-layer inward dependency layout (`domain` → pure stdlib core; `infrastructure` → Podman & MCP adapters; `application` → config, `stderr`-only structured logging, and DI composition root).
- **Safety Guardrails**: Strict allowlist validation (rejecting wildcards, traversal, control characters, and shell metacharacters), mandatory `confirm=true` on all 5 destructive tools, secret redaction across inspections/logs/exec/build errors, bounded pagination and output byte caps, configurable per-category timeouts, cooperative cancellation, and MCP progress notifications for pulls and builds.

## Prerequisites

- Linux workstation with **rootless Podman 5.x** running as a non-root user (`id -u > 0`).
- Python **3.12+** and **`uv`**.
- Active local rootless Podman socket for live usage:

```bash
systemctl --user enable --now podman.socket
test -S "${XDG_RUNTIME_DIR}/podman/podman.sock" && echo "Rootless Podman socket ready"
```

## Setup

```bash
uv sync --all-extras
```

## Running the Server (`stdio` Transport)

```bash
uv run podman-mcp
```

MCP client configuration example:

```json
{
  "mcpServers": {
    "podman": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/podman-mcp", "podman-mcp"],
      "env": {
        "PODMAN_MCP_LOG_LEVEL": "INFO"
      }
    }
  }
}
```

`stdout` carries exclusively MCP JSON-RPC frames; all structured JSON logs are emitted strictly to `stderr`.

## Configuration Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `PODMAN_SOCKET_PATH` | `${XDG_RUNTIME_DIR}/podman/podman.sock` | Local rootless Unix socket path (falls back to local `unix://` `CONTAINER_HOST`, then `${XDG_RUNTIME_DIR}/podman/podman.sock`, then `/run/user/{uid}/podman/podman.sock`) |
| `PODMAN_API_VERSION` | `v5.0.0` | Libpod REST API version prefix |
| `PODMAN_DEFAULT_TIMEOUT_SECONDS` | `15` | Timeout for standard read and lifecycle operations |
| `PODMAN_EXEC_TIMEOUT_SECONDS` | `30` | Default timeout for `exec_container_command` |
| `PODMAN_MAX_EXEC_TIMEOUT_SECONDS` | `120` | Hard upper cap for `exec_container_command` `timeout_seconds` (`>= PODMAN_EXEC_TIMEOUT_SECONDS`) |
| `PODMAN_PULL_TIMEOUT_SECONDS` | `300` | Timeout for `pull_image` |
| `PODMAN_BUILD_TIMEOUT_SECONDS` | `300` | Timeout for `build_image` |
| `PODMAN_DEFAULT_PAGE_LIMIT` | `20` | Default page `limit` for `list_*` tools |
| `PODMAN_MAX_PAGE_LIMIT` | `100` | Maximum page `limit` for `list_*` tools |
| `PODMAN_DEFAULT_LOG_LINES` | `100` | Default `tail` line count for `get_container_logs` |
| `PODMAN_MAX_LOG_LINES` | `1000` | Maximum `tail` line count for `get_container_logs` |
| `PODMAN_MAX_LOG_BYTES` | `65536` | Maximum byte cap for log responses |
| `PODMAN_MAX_EXEC_OUTPUT_BYTES` | `65536` | Maximum byte cap for exec output |
| `PODMAN_MAX_DOCKERFILE_BYTES` | `262144` | Maximum byte cap for inline Dockerfile builds |
| `PODMAN_MCP_LOG_LEVEL` | `INFO` | Structured JSON log level written to `stderr` |

## Tool Catalog (22 Tools)

### Containers (9)
- `list_containers`: Paginated list of local containers.
- `create_container`: Create and start a detached rootless container from an existing local image (no auto-pull).
- `inspect_container`: Inspect container metadata with secret redaction and no raw host bind paths.
- `start_container`: Start a created or stopped container.
- `stop_container` *(requires `confirm=true`)*: Gracefully stop a running container.
- `restart_container`: Restart a container.
- `remove_container` *(requires `confirm=true`)*: Remove a stopped/created container (never forces running deletion).
- `get_container_logs`: Fetch bounded, redacted logs (default 100 lines, byte-capped).
- `exec_container_command`: Execute a non-interactive argv command in a running container with bounded, redacted output and timeouts.

### Images (5)
- `list_images`: Paginated list of local images.
- `inspect_image`: Inspect image metadata with secret redaction.
- `pull_image`: Pull an image from Docker Hub (default for unqualified refs) or another public OCI registry with MCP progress notifications.
- `build_image`: Build a uniquely tagged local image from inline Dockerfile content using an isolated in-memory tar context with MCP progress notifications.
- `remove_image` *(requires `confirm=true`)*: Remove an unused local image (blocks in-use deletion).

### Volumes (4)
- `list_volumes`: Paginated list of local volumes.
- `inspect_volume`: Inspect volume metadata (redacted, host mountpoint omitted).
- `create_volume`: Create a uniquely named local volume.
- `remove_volume` *(requires `confirm=true`)*: Remove an unused local volume (blocks in-use deletion).

### Networks (4)
- `list_networks`: Paginated list of local networks.
- `inspect_network`: Inspect network metadata (redacted).
- `create_network`: Create a uniquely named local network.
- `remove_network` *(requires `confirm=true`)*: Remove an unused local network (blocks in-use deletion).

## Quality Gates

All offline quality gates run without requiring a live Podman daemon:

```bash
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy --strict src tests
uv run pytest -m "not integration"
```

Run live end-to-end integration tests against an active local rootless Podman socket:

```bash
uv run pytest -m integration
```
