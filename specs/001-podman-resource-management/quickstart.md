# Quickstart Validation Guide: Podman MCP Server v0

**Feature**: `001-podman-resource-management`  
**Date**: 2026-12-24  
**References**: [MCP Tool Catalog](./contracts/mcp-tools.md) | [Error Model](./contracts/error-model.md) | [Data Model](./data-model.md)

## 1. Prerequisites

- Linux host running **rootless Podman 5.x** (`podman --version`) as a non-root user (`id -u` > 0).
- Python **3.12+** and **`uv`** installed (`uv --version`).
- For live integration validation only: local rootless Podman socket active:
  ```bash
  systemctl --user enable --now podman.socket
  test -S "${XDG_RUNTIME_DIR}/podman/podman.sock" && echo "Rootless Podman socket ready"
  ```

## 2. Environment Setup

```bash
# Install runtime and development dependencies into the project virtual environment
uv sync --all-extras
```

### Configuration Environment Variables (All Optional)

| Variable | Default | Purpose |
|---|---|---|
| `PODMAN_SOCKET_PATH` | `${XDG_RUNTIME_DIR}/podman/podman.sock` | Local rootless Unix socket path; if unset, falls back to local `unix://` `CONTAINER_HOST` (remote URIs rejected with `REMOTE_HOST_UNSUPPORTED`), then `${XDG_RUNTIME_DIR}/podman/podman.sock`, then `/run/user/{uid}/podman/podman.sock` |
| `PODMAN_API_VERSION` | `v5.0.0` | Libpod REST API version prefix |
| `PODMAN_DEFAULT_TIMEOUT_SECONDS` | `15` | Timeout for standard read/lifecycle operations |
| `PODMAN_EXEC_TIMEOUT_SECONDS` | `30` | Default timeout for `exec_container_command` |
| `PODMAN_MAX_EXEC_TIMEOUT_SECONDS` | `120` | Hard upper cap for `exec_container_command` `timeout_seconds` (must be `>= PODMAN_EXEC_TIMEOUT_SECONDS`) |
| `PODMAN_PULL_TIMEOUT_SECONDS` | `300` | Timeout for `pull_image` |
| `PODMAN_BUILD_TIMEOUT_SECONDS` | `300` | Timeout for `build_image` |
| `PODMAN_DEFAULT_PAGE_LIMIT` | `20` | Default `limit` for `list_*` tools |
| `PODMAN_MAX_PAGE_LIMIT` | `100` | Hard upper cap for `limit` on `list_*` tools |
| `PODMAN_DEFAULT_LOG_LINES` | `100` | Default `tail` line count for `get_container_logs` |
| `PODMAN_MAX_LOG_LINES` | `1000` | Hard upper cap for `tail` |
| `PODMAN_MAX_LOG_BYTES` | `65536` | Hard byte cap for log responses (`truncated: true` if exceeded) |
| `PODMAN_MAX_EXEC_OUTPUT_BYTES` | `65536` | Hard byte cap for `exec_container_command` output |
| `PODMAN_MAX_DOCKERFILE_BYTES` | `262144` | Hard byte cap for inline `dockerfile` input |
| `PODMAN_MCP_LOG_LEVEL` | `INFO` | Structured log verbosity written exclusively to `stderr` |

## 3. Automated Quality Gates (Offline — No Live Podman Needed)

All four Constitutional Quality Gates run completely isolated from a live Podman daemon:

```bash
# 1. Linting & formatting
uv run ruff check src tests
uv run ruff format --check src tests

# 2. Strict static type checking
uv run mypy --strict src tests

# 3. Isolated async unit, contract, and hexagonal architecture boundary tests
uv run pytest -m "not integration"
```

**Expected Outcome**:
- Zero lint, formatting, or strict type errors.
- Hexagonal architecture boundary tests confirm `domain` imports nothing from `infrastructure`, `application`, or third-party packages, and `infrastructure` imports nothing from `application`.
- Contract tests confirm all 22 MCP tools expose typed English schemas and enforce `confirm=true` on all destructive operations.
- Every use case and MCP tool passes happy-path, validation/domain-error, and infrastructure/timeout tests.

## 4. Running the MCP Server (`stdio` Transport)

```bash
uv run podman-mcp
```

Example MCP client configuration snippet:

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

**Expected Transport Hygiene**:
- `stdout` emits only valid MCP JSON-RPC frames.
- Structured operational logs appear exclusively on `stderr`.

## 5. End-to-End Validation Scenarios (Live Rootless Podman)

Run the live integration suite (requires active rootless `podman.socket` and outbound network for public registry pull):

```bash
uv run pytest -m integration
```

Or validate interactively via an MCP client/inspector against the scenarios below:

### Scenario A — Full Multi-Resource Local Workflow (US1, US2, US3, US4)
1. **Pull a public image**: Call `pull_image(reference="docker.io/library/alpine:3.20")` -> returns `ok: true` with `id` and `normalized_reference`; emits MCP progress notifications if `progressToken` is set.
2. **Build an inline image**: Call `build_image(tag="podman-mcp-smoke:v1", dockerfile="FROM alpine:3.20\nCMD [\"sleep\", \"300\"]\n")` -> returns `ok: true` with `name: "podman-mcp-smoke"`, `tag: "v1"`, and `id`. Re-running with the same tag returns `ok: false`, `error.code: "RESOURCE_CONFLICT"`.
3. **Create volume & network**: Call `create_volume(name="mcp-smoke-vol")` and `create_network(name="mcp-smoke-net")` -> both return `ok: true`.
4. **Create & start container**: Call `create_container(name="mcp-smoke-app", image="podman-mcp-smoke:v1", env={"APP_MODE": "dev", "API_TOKEN": "super-secret-value"}, volumes=[{"volume_name": "mcp-smoke-vol", "target_path": "/data"}], network="mcp-smoke-net")` -> starts automatically in detached rootless mode (`started: true`).
5. **Inspect with secret redaction**: Call `inspect_container(container="mcp-smoke-app")` -> `env.APP_MODE == "dev"`, `env.API_TOKEN == "[REDACTED]"`, `rootless == true`, and no raw host paths exposed.
6. **Non-interactive exec & logs**:
   - Call `exec_container_command(container="mcp-smoke-app", command=["printf", "ok\npassword=topsecret\n"])` -> returns `exit_code: 0` with redacted output (`password=[REDACTED]`).
   - Call `get_container_logs(container="mcp-smoke-app")` -> returns bounded redacted logs (default `tail=100`).
7. **In-use deletion protection**:
   - Call `remove_container(container="mcp-smoke-app", confirm=true)` while running -> returns `INVALID_STATE`.
   - Call `remove_image(image="podman-mcp-smoke:v1", confirm=true)` -> returns `RESOURCE_IN_USE`.
   - Call `remove_volume(name="mcp-smoke-vol", confirm=true)` -> returns `RESOURCE_IN_USE`.
   - Call `remove_network(network="mcp-smoke-net", confirm=true)` -> returns `RESOURCE_IN_USE`.
8. **Graceful teardown with confirmation**:
   - Call `stop_container(container="mcp-smoke-app", confirm=true)` -> `ok: true`.
   - Call `remove_container(container="mcp-smoke-app", confirm=true)` -> `ok: true`.
   - Call `remove_image(image="podman-mcp-smoke:v1", confirm=true)`, `remove_volume(name="mcp-smoke-vol", confirm=true)`, `remove_network(network="mcp-smoke-net", confirm=true)` -> all `ok: true`.

### Scenario B — Safety Guardrails & Error Contracts (US5)
1. **No auto-pull on container create**: `create_container(name="missing-img-test", image="nonexistent-local-image:999")` -> `ok: false`, `error.code: "IMAGE_NOT_LOCAL"`.
2. **Missing confirmation**: `remove_volume(name="mcp-smoke-vol")` or `stop_container(container="mcp-smoke-app", confirm=false)` -> `ok: false`, `error.code: "CONFIRMATION_REQUIRED"`.
3. **Wildcard & injection rejection**: `remove_volume(name="data*", confirm=true)`, `inspect_container(container="../etc")`, `inspect_container(container="app;whoami")` -> `ok: false`, `error.code: "VALIDATION_ERROR"`.
4. **Remote host rejection**:
   - Passing a remote host URI in any tool parameter (e.g., `inspect_container(container="tcp://10.0.0.5:2375")`) -> `ok: false`, `error.code: "REMOTE_HOST_UNSUPPORTED"`.
   - Starting `podman-mcp` with `PODMAN_SOCKET_PATH="ssh://user@remote/run/podman.sock"` -> fails fast at startup with non-zero exit status and a structured `REMOTE_HOST_UNSUPPORTED` JSON log on `stderr` (zero bytes on `stdout`).
5. **Invalid log line count**: `get_container_logs(container="mcp-smoke-app", tail=0)` or `tail=99999` -> `ok: false`, `error.code: "VALIDATION_ERROR"` stating allowed range `1..1000`.
6. **Unavailable Podman service**: Pointing `PODMAN_SOCKET_PATH` to a non-existent local socket `/run/user/$(id -u)/podman/missing.sock` -> every tool returns `ok: false`, `error.code: "PODMAN_UNAVAILABLE"` with zero stack traces or host paths leaked.
7. **Latency & non-blocking concurrency**: Standard read and lifecycle calls (`list_*`, `inspect_*`, `start`, `stop`, `restart`, `remove_*`) complete in `< 2s` under normal local runtime conditions, and invoking `list_containers` while `pull_image` is in flight completes in `< 2s` without waiting for the pull to finish (SC-005).
