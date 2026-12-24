# Phase 0 Research: Podman MCP Server v0 — Local Resource Management

**Feature**: `001-podman-resource-management`  
**Date**: 2026-12-24  
**Status**: Complete (all technical unknowns resolved)

## 1. Runtime Language & Environment

- **Decision**: Python `>=3.12` (targeting CPython 3.13+ on Linux, managed with `uv`).
- **Rationale**:
  - The target workstation provides CPython 3.13.5, CPython 3.15.3, `uv 0.14.0`, and `podman 5.4.2` (no Node.js, Go, or Rust toolchains installed).
  - Python's native `asyncio`, `dataclasses`, `typing.Protocol`, `re`, `tarfile`, `logging`, and `ast` standard libraries allow a pure, zero-dependency `domain` core while supporting strict static typing (`mypy --strict`) and fast asynchronous unit testing (`pytest-asyncio`).
  - Matches the constitution's architectural assumptions (`asyncio` event loop, no `shell=True`, standard library first).
- **Alternatives considered**:
  - *TypeScript / Node.js*: Not installed in the target environment and adds runtime/toolchain overhead.
  - *Go*: Not installed in the target environment; slower iteration for dynamic Pydantic/JSON Schema MCP contracts.

## 2. MCP Server Framework & Structured Output Contracts

- **Decision**: Official Python MCP SDK (`mcp`, using `mcp.server.fastmcp.FastMCP` and `Context`) over `stdio` transport with Pydantic v2 models for tool input and output schemas.
- **Rationale**:
  - `FastMCP` automatically generates JSON Schema definitions from Pydantic v2 models and Python type annotations, guaranteeing that published MCP tool schemas stay strictly synchronized with runtime validation (FR-002, SC-006, Constitution Principle II).
  - `Context.report_progress(progress, total, message)` provides native support for MCP progress notifications during long-running `pull_image` and `build_image` operations when clients supply a `progressToken` (FR-009, Constitution Principle IV).
  - `mcp` natively supports `asyncio` tool handlers and cooperative cancellation (`asyncio.CancelledError`), enabling concurrent execution of independent tool calls without global locks.
  - `mcp` already depends on `pydantic` and `httpx`, meaning declaring `mcp`, `pydantic`, and `httpx` introduces zero redundant transitive ecosystems (Constitution Principle VIII).
- **Alternatives considered**:
  - *Low-level `mcp.server.Server` with manual JSON Schema dicts*: Higher maintenance burden and greater risk of schema drift between tool declarations and runtime validation.
  - *Third-party standalone `fastmcp` package*: Unnecessary extra dependency when the official `mcp` SDK includes `FastMCP`.

## 3. Podman API Communication Strategy (Async Rootless Unix Domain Socket)

- **Decision**: Direct asynchronous HTTP communication with the **Podman Libpod REST API v5** (`/v5.0.0/libpod/...`) over the local rootless Unix domain socket using:
  1. `httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(uds=socket_path))` for all standard REST and NDJSON streaming endpoints.
  2. Python stdlib `asyncio.open_unix_connection(socket_path)` specifically for the HTTP-hijacked `POST /v5.0.0/libpod/exec/{id}/start` stream.
- **Rationale**:
  - **No CLI subprocesses**: Strictly obeys Constitution Principle I (zero shell execution, zero CLI output parsing).
  - **Why not `podman-py`?** The official `podman-py` library is built on synchronous `requests` / `urllib3`, which blocks the `asyncio` event loop and violates Constitution Principle IV.
  - **Why `httpx` over `aiohttp`?** `httpx` is already pulled in by `mcp`, supports Unix domain sockets natively via `AsyncHTTPTransport(uds=...)`, supports concurrent connection pooling across async tasks, supports `async with client.stream(...)` for streaming pull/build/logs with immediate cancellation, and provides granular per-request `httpx.Timeout`.
  - **Why `asyncio.open_unix_connection` for `exec/{id}/start`?** Podman's `/libpod/exec/{id}/start` endpoint with `Detach: false` performs an HTTP connection hijack (`200 OK` or `101 Switching Protocols` followed by raw multiplexed Docker/Podman frames). High-level HTTP clients like `httpx` manage pooled HTTP/1.1 lifecycles that can stall or fail on hijacked raw streams. Using stdlib `asyncio.open_unix_connection` for this single endpoint gives deterministic, non-blocking async reads with exact timeout and byte-cap enforcement and zero extra dependencies.
- **Alternatives considered**:
  - *`podman-py` wrapped in `asyncio.to_thread`*: Adds a synchronous dependency, hides cancellation semantics, and risks leaking background threads on timeout/cancel.
  - *`aiohttp`*: Duplicates HTTP client functionality already provided by `httpx` (violates Principle VIII).
  - *Podman Docker-compat endpoints (`/v1.4x/...`)*: Native Libpod `/v5.0.0/libpod/...` endpoints expose Podman's native rootless metadata (`host.security.rootless`), `SpecGenerator`, native network/volume/build endpoints, and cleaner error JSON payloads (`cause`, `message`, `response`).

## 4. Podman Libpod v5 Endpoint & Protocol Details

Verified endpoint mapping against Podman 5.x Libpod REST API:

| Resource / Operation | Method & Path | Key Notes |
|---|---|---|
| Runtime rootless check | `GET /v5.0.0/libpod/info` | Verify `host.security.rootless is True`; reject rootful daemon immediately (FR-001). |
| List containers | `GET /v5.0.0/libpod/containers/json?all=true` | Returns list of container summaries; paginated and sorted in domain. |
| Create container | `POST /v5.0.0/libpod/containers/create` | Uses `SpecGenerator` JSON (`name`, `image`, `command`, `env`, `portmappings`, `volumes` as `NamedVolume`, `networks`). Pre-verify local image existence (`GET /v5.0.0/libpod/images/{ref}/exists`) so missing images never trigger auto-pull (FR-013). |
| Inspect container | `GET /v5.0.0/libpod/containers/{name}/json` | Returns full inspect JSON; mapped and redacted before leaving domain (FR-007, FR-014). |
| Start container | `POST /v5.0.0/libpod/containers/{name}/start` | `204` success; `304` mapped to `InvalidResourceStateError` ("already running"); `404` -> `ResourceNotFoundError`. |
| Stop container | `POST /v5.0.0/libpod/containers/{name}/stop?t={timeout}` | `204` success; `304` mapped to `InvalidResourceStateError` ("already stopped"); `404` -> `ResourceNotFoundError`. |
| Restart container | `POST /v5.0.0/libpod/containers/{name}/restart?t={timeout}` | `204` success; `404` -> `ResourceNotFoundError`. |
| Remove container | `DELETE /v5.0.0/libpod/containers/{name}?force=false&v=false` | Never passes `force=true`; running container pre-check or `409` mapped to `InvalidResourceStateError` instructing caller to stop first (FR-016). |
| Container logs | `GET /v5.0.0/libpod/containers/{name}/logs?stdout=...&stderr=...&tail={n}&timestamps=...&follow=false` | Non-TTY streams use 8-byte multiplexed header (`[stream_type, 0, 0, 0, size_be_u32]`); TTY containers return raw stream. Demuxed, byte-capped, and redacted. |
| Exec create | `POST /v5.0.0/libpod/containers/{name}/exec` | Body: `{"AttachStdout": true, "AttachStderr": true, "AttachStdin": false, "Tty": false, "Cmd": [...], "Env": [...], "WorkingDir": ...}`. |
| Exec start | `POST /v5.0.0/libpod/exec/{id}/start` | Body: `{"Detach": false, "Tty": false}` over `asyncio.open_unix_connection`; reads multiplexed 8-byte frames up to byte cap & timeout. |
| Exec inspect | `GET /v5.0.0/libpod/exec/{id}/json` | Retrieves authoritative `ExitCode` after exec stream finishes. |
| List images | `GET /v5.0.0/libpod/images/json` | Returns local image list; paginated in domain. |
| Image exists | `GET /v5.0.0/libpod/images/{name}/exists` | `204` exists locally; `404` does not exist locally (used by `create_container` and `build_image` conflict check). |
| Inspect image | `GET /v5.0.0/libpod/images/{name}/json` | Returns image metadata; redacted before leaving domain. |
| Pull image | `POST /v5.0.0/libpod/images/pull?reference={ref}&tlsVerify=true` | Streams NDJSON lines (`stream`, `error`, `id`, `images`). Unqualified names normalized with default `docker.io/` (or `docker.io/library/` for single-segment names like `postgres:15`). Emits progress notifications. |
| Build image | `POST /v5.0.0/libpod/build?t={tag}&dockerfile=Dockerfile&rm=true` | Body: in-memory `tarfile` (`application/x-tar`) containing only `Dockerfile` bytes. Streams JSON progress lines (`stream`, `error`). Pre-checks tag existence to return `ResourceConflictError` on duplicate tag (FR-022). |
| Remove image | `DELETE /v5.0.0/libpod/images/{name}?force=false` | Never passes `force=true`; `409` (or pre-check against containers) returns `ResourceInUseError`. |
| List volumes | `GET /v5.0.0/libpod/volumes/json` | Returns local volumes; host `Mountpoint` omitted from public contract to satisfy FR-003. |
| Create volume | `POST /v5.0.0/libpod/volumes/create` | Body: `{"Name": ..., "Labels": ...}`. Pre-checks existence via inspect/exists so duplicate names deterministically return `ResourceConflictError` (FR-025). |
| Inspect volume | `GET /v5.0.0/libpod/volumes/{name}/json` | Returns redacted volume metadata without leaking host filesystem mount paths. |
| Remove volume | `DELETE /v5.0.0/libpod/volumes/{name}?force=false` | Never passes `force=true`; `409` mapped to `ResourceInUseError`. |
| List networks | `GET /v5.0.0/libpod/networks/json` | Returns local networks; paginated in domain. |
| Create network | `POST /v5.0.0/libpod/networks/create` | Body: `{"name": ..., "internal": ..., "labels": ...}`. Pre-checks existence or maps `409` to `ResourceConflictError` (FR-028). |
| Inspect network | `GET /v5.0.0/libpod/networks/{name}/json` | Returns redacted network metadata. |
| Remove network | `DELETE /v5.0.0/libpod/networks/{name}?force=false` | Never passes `force=true`; `409` (or active container attachment check) mapped to `ResourceInUseError`. |

## 5. Rootless Security & Socket Resolution

- **Decision**: Multi-layered rootless enforcement:
  1. **Default socket discovery**: Resolves `PODMAN_SOCKET_PATH` (or `CONTAINER_HOST` if local `unix://`), falling back to `$XDG_RUNTIME_DIR/podman/podman.sock`, then `/run/user/{os.geteuid()}/podman/podman.sock`.
  2. **Process & URI validation**: Rejects running as UID 0 (`os.geteuid() == 0`), rejects any non-local URI scheme (`tcp://`, `http://`, `https://`, `ssh://`, `podman+ssh://`), and rejects known rootful socket paths (`/run/podman/podman.sock`, `/var/run/podman/podman.sock`, `/var/run/docker.sock`).
  3. **Socket ownership check**: When the socket file exists, verifies `os.stat(socket_path).st_uid == os.geteuid()` and `stat.S_ISSOCK(mode)`.
  4. **Runtime daemon verification**: Calls `GET /v5.0.0/libpod/info` on first connection (cached for adapter instance; invalidated on connection failure) and asserts `host.security.rootless is True`. If `False`, raises `RootlessRequiredError`.
- **Rationale**: Defense-in-depth satisfies FR-001 and Constitution Principle I even if a user accidentally misconfigures symlinks or environment variables.
- **Alternatives considered**:
  - *Checking socket path string only*: Bypassable via symlinks or custom rootful socket locations.

## 6. Inline Dockerfile Build Context Isolation

- **Decision**: Construct an ephemeral tar archive entirely in memory using Python stdlib `io.BytesIO` and `tarfile.open(fileobj=buf, mode="w")` containing a single entry named `Dockerfile` (encoded UTF-8, mode `0o644`).
- **Rationale**:
  - Zero host temporary directories or files created; impossible to leak leftover build artifacts on error or cancellation (FR-022, Edge Cases).
  - Strictly enforces v0 scope: no host filesystem files can ever be read or copied into the build context (`COPY`/`ADD` of host files cleanly fails inside Podman build).
  - Enforces a configurable max Dockerfile size (default 256 KiB) and rejects empty content or NUL bytes before reaching Podman.
- **Alternatives considered**:
  - *`tempfile.TemporaryDirectory` on disk*: Unnecessary disk I/O and cleanup risk on abrupt termination.

## 7. Secret Redaction & Host Path Sanitization

- **Decision**: Implement a pure-domain `SecretRedactor` service (stdlib `re` only) applied to:
  1. Key-value maps (container/image environment variables, labels, volume/network options): masks values for sensitive key patterns (`PASSWORD`, `PASSWD`, `PWD`, `SECRET`, `TOKEN`, `API_KEY`, `APIKEY`, `PRIVATE_KEY`, `AUTH`, `CREDENTIAL`, `BEARER`, `JWT`, `COOKIE`, `SESSION`, `DSN`, `DATABASE_URL`, `CONNECTION_STRING`, `ACCESS_KEY`, `CLIENT_SECRET`, `SIGNING_KEY`, `ENCRYPTION_KEY`) with `"[REDACTED]"`.
  2. Free-text outputs (container logs, exec stdout/stderr, build failure excerpts): redacts embedded URL credentials (`scheme://user:pass@host`), `Authorization: Bearer/Basic ...`, inline `key=value` / JSON `"key": "value"` secrets, known provider token prefixes (`ghp_`, `gho_`, `github_pat_`, `sk-`, `AKIA`, `AIza`, `xoxb-`, `xoxp-`, `glpat-`), JWTs (`eyJ...`), and PEM private key blocks.
  3. Error messages: sanitizes host filesystem paths (e.g., `/home/...`, `/run/user/...`, `/var/...`, `/tmp/...`) and never includes Python tracebacks (FR-003, FR-007).
- **Rationale**: Centralizing redaction in `domain/services/redactor.py` ensures every use case enforces redaction uniformly regardless of adapter, and allows exhaustive pure-unit testing without a live Podman daemon.

## 8. Externalized Configuration & Stdout Transport Hygiene

- **Decision**:
  - Configuration loaded via a frozen dataclass in `application/config.py` reading environment variables (`PODMAN_SOCKET_PATH`, `PODMAN_API_VERSION`, `PODMAN_DEFAULT_TIMEOUT_SECONDS`, `PODMAN_EXEC_TIMEOUT_SECONDS`, `PODMAN_MAX_EXEC_TIMEOUT_SECONDS`, `PODMAN_PULL_TIMEOUT_SECONDS`, `PODMAN_BUILD_TIMEOUT_SECONDS`, `PODMAN_DEFAULT_PAGE_LIMIT`, `PODMAN_MAX_PAGE_LIMIT`, `PODMAN_DEFAULT_LOG_LINES`, `PODMAN_MAX_LOG_LINES`, `PODMAN_MAX_LOG_BYTES`, `PODMAN_MAX_EXEC_OUTPUT_BYTES`, `PODMAN_MAX_DOCKERFILE_BYTES`, `PODMAN_MCP_LOG_LEVEL`) with conservative defaults and upper-bound validation.
  - Logging configured in `application/logging.py` using Python stdlib `logging` with a structured JSON formatter writing strictly to `sys.stderr`. Root logger handlers writing to `sys.stdout` are explicitly prevented.
- **Rationale**: Preserves MCP `stdio` JSON-RPC framing (Constitution Principle VII) while keeping zero third-party config/logging dependencies (Principle VIII).

## 9. Testing & Quality Gate Tooling

- **Decision**:
  - `pytest` + `pytest-asyncio` (`asyncio_mode = "auto"`) for async unit, contract, architecture, and opt-in integration tests.
  - `mypy --strict` for static type checking across `src/` and `tests/`.
  - `ruff check` + `ruff format --check` for linting and formatting.
  - In-memory fake port implementations (`FakeContainerPort`, `FakeImagePort`, `FakeVolumePort`, `FakeNetworkPort`) for 100% isolated unit testing of every use case and MCP tool handler (Constitution Principle V).
  - AST-based architectural boundary tests in `tests/architecture/test_hexagonal_boundaries.py` verifying zero outward/forbidden imports in `domain` and `infrastructure` (Constitution Quality Gate 4).
- **Rationale**: All four Constitution Quality Gates run deterministically in CI and locally without requiring a running Podman daemon.
