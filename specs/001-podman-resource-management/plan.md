# Implementation Plan: Podman MCP Server v0 — Local Resource Management

**Branch**: `001-podman-resource-management` | **Date**: 2026-12-24 | **Spec**: [spec.md](./spec.md)  
**Input**: Feature specification from `/specs/001-podman-resource-management/spec.md`

## Summary

Build **Podman MCP Server v0**, a local rootless Model Context Protocol (MCP) server exposing 22 strongly-typed English tools for managing Podman containers (list, create-and-start detached, inspect, start, stop, restart, remove, bounded logs, non-interactive exec), images (list, inspect, pull from Docker Hub/public OCI registries, inline Dockerfile build in an isolated in-memory tar context, remove), volumes (list, inspect, create, remove), and networks (list, inspect, create, remove).

The server is designed strictly with **Hexagonal Architecture (Ports & Adapters)** in Python 3.12+ (`asyncio`), communicating exclusively with the local rootless **Podman Libpod REST API v5** over its Unix domain socket via `httpx.AsyncClient(transport=AsyncHTTPTransport(uds=...))` and Python stdlib `asyncio.open_unix_connection` for hijacked non-interactive exec streams—zero CLI subprocesses, zero shell interpolation, mandatory confirmation on destructive operations, allowlist validation, secret redaction, bounded paginated outputs, configurable timeouts, cooperative cancellation, and MCP progress notifications for long-running pulls and builds.

## Technical Context

**Language/Version**: Python `>=3.12` (targeting CPython 3.13+ on Linux, managed with `uv`)  
**Primary Dependencies**:
- Runtime (3 direct packages, aligned with MCP SDK dependency graph — Principle VIII):
  - `mcp` (official Python MCP SDK — `FastMCP`, `stdio` transport, `Context.report_progress`)
  - `pydantic` (v2 strict typed input/output contract models; transitive dependency of `mcp`)
  - `httpx` (async Unix-domain-socket HTTP client for Podman Libpod REST API v5; transitive dependency of `mcp`)
- Standard Library First (zero extra runtime libs): `asyncio`, `dataclasses`, `typing`, `enum`, `re`, `io`, `tarfile`, `json`, `logging`, `os`, `stat`, `datetime`, `ipaddress`, `urllib.parse`, `ast`
- Dev / Quality Gates: `pytest`, `pytest-asyncio`, `ruff`, `mypy`

**Storage**: N/A (stateless MCP server; all resource state lives in the local rootless Podman daemon)  
**Testing**: `pytest` + `pytest-asyncio` (isolated async unit tests with in-memory fake ports, contract schema tests, AST-based hexagonal import-boundary tests, and separate `@pytest.mark.integration` live rootless Podman tests)  
**Target Platform**: Linux workstations with local rootless Podman 5.x (`$XDG_RUNTIME_DIR/podman/podman.sock`)  
**Project Type**: Local MCP server CLI (`podman-mcp` over `stdio` JSON-RPC 2.0)  
**Performance Goals**:
- Standard read & lifecycle tools (`list_*`, `inspect_*`, `start`, `stop`, `restart`, `remove_*`, `create_*`) respond in `< 2s` under normal local runtime conditions (SC-005).
- Fast read operations remain completely non-blocking while concurrent `pull_image` or `build_image` operations are in flight (FR-009, SC-005).

**Constraints**:
- Local rootless Podman only (UID > 0, local Unix socket owned by current UID, `/libpod/info` `host.security.rootless == True`; remote hosts and rootful sockets rejected).
- Zero shell/CLI execution (`subprocess` / `os.system` / `shell=True` prohibited).
- Strict `stdout` hygiene: MCP JSON-RPC exclusively on `stdout`; structured JSON logs exclusively on `stderr`.
- Bounded outputs: pagination defaults (`limit=20`, max `100`), default log tail `100` (max `1000`), hard byte caps (`64 KiB` logs/exec output, `256 KiB` inline Dockerfile).
- Strict English-only schemas, code, error messages, logs, tests, and docs.

**Scale/Scope**: 22 MCP tools across 4 resource domains (9 Container, 5 Image, 4 Volume, 4 Network), 14 canonical structured error codes, single local developer workstation.

## Constitution Check

*GATE: Evaluated before Phase 0 research and re-verified after Phase 1 design.*

| Principle | Pre-Design Status | Post-Design Verification & Architectural Mechanism |
|---|---|---|
| **I. Rootless Security & Safe Execution** | PASS | Verified. Multi-layer rootless enforcement (UID > 0, reject remote/rootful URIs, socket owner UID check, runtime `/libpod/info` `rootless=True` assertion). All Podman interactions go via UDS HTTP (`httpx` + `asyncio.open_unix_connection`); zero CLI/shell calls. Destructive tools (`stop_container`, `remove_*`) require exact identifier + `confirm=True`. `SecretRedactor` in `domain/services/redactor.py` redacts credentials across inspections, logs, exec output, and build errors. |
| **II. Strict Input Validation & Typed Contracts** | PASS | Verified. Pure-domain value objects (`domain/value_objects/`) validate all identifier, path, and key inputs against OCI/Podman allowlists (rejecting wildcards `*`/`?`, `""`, `.`, `..`, control chars, shell metacharacters, and remote URIs) and enforce NUL-byte, size, and structural guards on non-shell payload inputs (`CommandArgs`, `EnvVarValue`, `InlineDockerfile`) before touching ports. Infrastructure exposes Pydantic v2 `ToolSuccess[T]` / `ToolError` models with 14 canonical error codes and sanitized English messages (zero stack traces or host paths); tool signatures declare clean JSON Schema types and defer range/allowlist checks into `error_handler`-wrapped handlers so invalid values always return `ToolError(code="VALIDATION_ERROR")`. |
| **III. Hexagonal Architecture & Clean Code** | PASS | Verified. Strict 3-layer layout (`domain` -> zero external/inward-only deps; `infrastructure` -> depends only on `domain`; `application` -> composition root depending on `domain` and `infrastructure`). Enforced automatically by AST import-boundary test `tests/architecture/test_hexagonal_boundaries.py`. |
| **IV. Non-Blocking Async Execution & Timeouts** | PASS | Verified. Full `asyncio` stack (`FastMCP`, async use cases, async `Protocol` ports, `httpx.AsyncClient`, `asyncio.open_unix_connection`). No global locks; concurrent invocations execute independently. Per-category timeouts (`default`, `exec`, `pull`, `build`), cooperative `asyncio.CancelledError` propagation, and `ProgressReporter` port wired to MCP `Context.report_progress` for `pull_image` and `build_image`. |
| **V. Test-Driven Development** | PASS | Verified. Plan mandates strict Red-Green-Refactor in task breakdown with isolated in-memory fake ports (`tests/fakes/`) covering happy path, domain/validation errors, and infrastructure/timeout/unavailable errors for every use case and MCP tool, plus separate `@pytest.mark.integration` suite. |
| **VI. Context Protection & Bounded Outputs** | PASS | Verified. All 4 `list_*` tools support `limit` (default 20, max 100) and `offset` with `PaginationMetadata`. `get_container_logs` enforces `tail` default 100 (range `1..max_log_lines`) and `max_log_bytes` truncation flag; `exec_container_command` enforces `max_exec_output_bytes` truncation flag. |
| **VII. Externalized Config & Transport Hygiene** | PASS | Verified. All socket paths, timeouts, pagination/log/exec/Dockerfile limits, and log levels loaded from env vars in `application/config.py`. Structured JSON logs configured strictly to `sys.stderr` in `application/logging.py`; zero writes to `sys.stdout`. |
| **VIII. Standard Library First & Dependency Discipline** | PASS | Verified. Only 3 justified runtime dependencies (`mcp`, `pydantic`, `httpx` — where `pydantic` and `httpx` are already transitive dependencies of `mcp`). Config, logging, regex validation, redaction, in-memory tar build context, hijacked UDS exec streaming, and architecture tests all use Python stdlib. |
| **IX. English-Only Standard** | PASS | Verified. All source symbols, Pydantic schemas, tool descriptions, error codes/messages/hints, logs, tests, and documentation are in concise English. |

**Quality Gates Mapping**:
1. **Linting & Formatting**: `uv run ruff check src tests && uv run ruff format --check src tests`
2. **Static Type Checking**: `uv run mypy --strict src tests`
3. **Async Unit Test Suite**: `uv run pytest -m "not integration"`
4. **Contract & Architecture Check**: `tests/contract/test_mcp_contracts.py` + `tests/architecture/test_hexagonal_boundaries.py`

**Gate Result**: **PASS** (zero constitution violations).

## Project Structure

### Documentation (this feature)

```text
specs/001-podman-resource-management/
├── plan.md                  # This file (/speckit-plan output)
├── research.md              # Phase 0 research decisions & Libpod v5 API findings
├── data-model.md            # Phase 1 domain entities, value objects & state rules
├── quickstart.md            # Phase 1 runnable setup, quality gates & E2E scenarios
├── contracts/
│   ├── error-model.md       # Standardized ToolSuccess / ToolError envelope & 14 codes
│   └── mcp-tools.md         # Complete typed catalog of all 22 MCP tools
├── checklists/
│   └── requirements.md      # Spec quality validation checklist
└── tasks.md                 # Phase 2 output (/speckit-tasks — not created here)
```

### Source Code (repository root)

```text
pyproject.toml
README.md
src/
└── podman_mcp/
    ├── __init__.py
    ├── domain/                              # INNERMOST CORE — stdlib ONLY, zero external deps
    │   ├── __init__.py
    │   ├── exceptions.py                    # DomainError hierarchy (14 canonical error codes)
    │   ├── entities/
    │   │   ├── __init__.py
    │   │   ├── container.py                 # ContainerState, ContainerSummary, ContainerDetails, ContainerCreateSpec, ContainerLogResult, ExecResult
    │   │   ├── image.py                     # ImageSummary, ImageDetails, PullImageResult, BuildImageResult
    │   │   ├── volume.py                    # VolumeSummary, VolumeDetails
    │   │   ├── network.py                   # NetworkSubnet, NetworkSummary, NetworkDetails
    │   │   └── pagination.py                # PaginationRequest, Page[T] (bounds injected from application layer; zero config imports in domain)
    │   ├── value_objects/
    │   │   ├── __init__.py
    │   │   ├── guards.py                    # Shared pre-validation (remote URI, wildcard, traversal, shell chars)
    │   │   ├── identifiers.py               # ContainerName, ContainerIdOrName, VolumeName, NetworkName, NetworkIdOrName
    │   │   ├── images.py                    # ImageReference, ImageIdOrReference, ImageBuildTag, InlineDockerfile
    │   │   └── container_config.py          # ContainerPath, EnvVarKey, EnvVarValue, CommandArgs, PortMapping, VolumeMount, LabelMap
    │   ├── services/
    │   │   ├── __init__.py
    │   │   ├── redactor.py                  # SecretRedactor + host path sanitizer
    │   │   └── pagination.py                # Deterministic bounded pagination service
    │   ├── ports/
    │   │   ├── __init__.py
    │   │   ├── container_port.py            # ContainerPort async Protocol
    │   │   ├── image_port.py                # ImagePort async Protocol
    │   │   ├── volume_port.py               # VolumePort async Protocol
    │   │   ├── network_port.py              # NetworkPort async Protocol
    │   │   └── progress.py                  # ProgressReporter async Protocol
    │   └── use_cases/
    │       ├── __init__.py
    │       ├── containers/
    │       │   ├── __init__.py
    │       │   ├── list_containers.py
    │       │   ├── create_container.py
    │       │   ├── inspect_container.py
    │       │   ├── lifecycle.py             # StartContainer, StopContainer, RestartContainer, RemoveContainer
    │       │   ├── get_logs.py
    │       │   └── exec_command.py
    │       ├── images/
    │       │   ├── __init__.py
    │       │   ├── list_images.py
    │       │   ├── inspect_image.py
    │       │   ├── pull_image.py
    │       │   ├── build_image.py
    │       │   └── remove_image.py
    │       ├── volumes/
    │       │   ├── __init__.py
    │       │   ├── list_volumes.py
    │       │   ├── inspect_volume.py
    │       │   ├── create_volume.py
    │       │   └── remove_volume.py
    │       └── networks/
    │           ├── __init__.py
    │           ├── list_networks.py
    │           ├── inspect_network.py
    │           ├── create_network.py
    │           └── remove_network.py
    ├── infrastructure/                      # ADAPTERS — depends ONLY on domain + mcp/httpx/pydantic
    │   ├── __init__.py
    │   ├── podman/                          # Driven adapter (local rootless Podman UDS REST v5)
    │   │   ├── __init__.py
    │   │   ├── exceptions.py                # Low-level transport/API error translator -> DomainError
    │   │   ├── client.py                    # PodmanSocketClient (httpx UDS + rootless checks + timeouts)
    │   │   ├── stream.py                    # 8-byte stream demuxer, asyncio UDS exec hijack, in-memory tar builder
    │   │   ├── mappers.py                   # Libpod v5 JSON <-> domain entity mappers
    │   │   └── adapters/
    │   │       ├── __init__.py
    │   │       ├── container_adapter.py
    │   │       ├── image_adapter.py
    │   │       ├── volume_adapter.py
    │   │       └── network_adapter.py
    │   └── mcp/                             # Driving adapter (FastMCP tools & Pydantic v2 contracts)
    │       ├── __init__.py
    │       ├── error_handler.py             # Exception -> sanitized ToolError mapper
    │       ├── progress.py                  # MCP Context.report_progress -> ProgressReporter adapter
    │       ├── schemas/
    │       │   ├── __init__.py
    │       │   ├── common.py                # ToolSuccess[T], ToolError, ErrorDetail, PaginationSchema
    │       │   ├── containers.py
    │       │   ├── images.py
    │       │   ├── volumes.py
    │       │   └── networks.py
    │       ├── tools/
    │       │   ├── __init__.py
    │       │   ├── container_tools.py       # 9 container MCP tools
    │       │   ├── image_tools.py           # 5 image MCP tools
    │       │   ├── volume_tools.py          # 4 volume MCP tools
    │       │   └── network_tools.py         # 4 network MCP tools
    │       └── server.py                    # FastMCP server factory registering all 22 tools
    └── application/                         # COMPOSITION ROOT — depends on domain + infrastructure
        ├── __init__.py
        ├── config.py                        # Env-var configuration loader + rootless URI/path validator
        ├── logging.py                       # Structured JSON logger to sys.stderr only
        ├── container.py                     # Dependency injection wiring all ports, use cases, & MCP server
        └── main.py                          # CLI entrypoint (`podman-mcp`) running stdio transport

tests/
├── conftest.py                              # Shared async fixtures & fake port builders
├── fakes/
│   ├── __init__.py
│   ├── container_fake.py
│   ├── image_fake.py
│   ├── volume_fake.py
│   └── network_fake.py
├── unit/
│   ├── domain/
│   │   ├── test_value_objects.py
│   │   ├── test_redactor.py
│   │   ├── test_pagination.py
│   │   ├── test_container_use_cases.py
│   │   ├── test_image_use_cases.py
│   │   ├── test_volume_use_cases.py
│   │   └── test_network_use_cases.py
│   ├── infrastructure/
│   │   ├── test_podman_client.py            # MockTransport UDS tests (timeouts, errors, rootless check)
│   │   ├── test_podman_stream.py            # 8-byte demuxer, in-memory tar builder, exec framing tests
│   │   ├── test_podman_mappers.py
│   │   ├── test_podman_adapters.py
│   │   ├── test_mcp_error_handler.py
│   │   ├── test_mcp_progress.py
│   │   ├── test_concurrency_and_cancellation.py
│   │   └── test_mcp_tools.py                # Happy path, validation error, & infra error for all 22 tools
│   └── application/
│       ├── test_config.py                   # Remote/rootful URI rejection, env bounds
│       ├── test_container.py                # DI wiring, FastMCP registration, startup fail-fast
│       └── test_logging.py                  # Verifies stderr-only structured logging (zero stdout)
├── contract/
│   └── test_mcp_contracts.py                # Verifies schemas, English descriptions, confirm guardrails
├── architecture/
│   └── test_hexagonal_boundaries.py         # AST import-graph enforcement for domain & infrastructure
└── integration/
    └── test_podman_live.py                  # @pytest.mark.integration E2E against live rootless Podman
```

**Structure Decision**: Single Python package (`src/podman_mcp`) using the `src/` layout strictly partitioned into the three constitutional hexagonal layers (`domain`, `infrastructure`, `application`), paired with mirrored `tests/` suites (`unit`, `contract`, `architecture`, `integration`). Every layer's dependency direction is machine-verified by `tests/architecture/test_hexagonal_boundaries.py`.

## Complexity Tracking

No Constitution Check violations. Zero deviations or complexity exceptions required.
