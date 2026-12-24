---

description: "Actionable, dependency-ordered task list for Podman MCP Server v0 — Local Resource Management"
---

# Tasks: Podman MCP Server v0 — Local Resource Management

**Input**: Design documents from `/specs/001-podman-resource-management/`
**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/mcp-tools.md](./contracts/mcp-tools.md), [contracts/error-model.md](./contracts/error-model.md), [quickstart.md](./quickstart.md)

**Tests**: MANDATORY per Constitution Principle V (strict TDD Red-Green-Refactor). Failing async unit tests using in-memory fakes MUST be written before production implementation in every phase, covering happy path, domain/validation errors, and infrastructure/timeout exceptions.

**Organization**: Tasks are grouped by user story (`US1`–`US5`) to enable independent implementation, testing, and incremental delivery following the three-layer Hexagonal Architecture (`domain` → `infrastructure` → `application`).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story this task belongs to (`US1`, `US2`, `US3`, `US4`, `US5`)
- Include exact file paths in descriptions

## Path Conventions

- Source code: `src/podman_mcp/{domain,infrastructure,application}/`
- Tests: `tests/{fakes,unit,contract,architecture,integration}/`

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Initialize the Python 3.12+ `uv` project, hexagonal package layout, and quality-gate tooling.

- [ ] T001 Create hexagonal package directories and `__init__.py` files across `src/podman_mcp/domain/`, `src/podman_mcp/infrastructure/`, `src/podman_mcp/application/`, and `tests/` per `plan.md`
- [ ] T002 Create `pyproject.toml` defining Python `>=3.12`, runtime dependencies (`mcp`, `pydantic`, `httpx`), dev dependencies (`pytest`, `pytest-asyncio`, `ruff`, `mypy`), `podman-mcp = "podman_mcp.application.main:main"` script entrypoint, and strict `ruff`, `mypy`, and `pytest` (`asyncio_mode = "auto"`, `integration` marker) configuration
- [ ] T003 Install dependencies via `uv sync --all-extras` and verify baseline `ruff`, `mypy`, and `pytest` commands run cleanly from `pyproject.toml`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Build the shared hexagonal core (`domain` exceptions, allowlist value objects, pagination, redaction, shared ports), rootless UDS Podman HTTP client, MCP envelope/error/progress foundation, externalized config, and `stderr`-only structured logging.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

### Tests for Foundational Phase (TDD — Write First, Ensure They FAIL) ⚠️

- [ ] T004 [P] Write failing unit tests for global pre-validation guards and all domain value objects (`ContainerName`, `ContainerIdOrName`, `VolumeName`, `NetworkName`, `NetworkIdOrName`, `ImageReference`, `ImageIdOrReference`, `ImageBuildTag`, `ContainerPath`, `EnvVarKey`, `EnvVarValue`, `CommandArgs`, `PortMapping`, `VolumeMount`, `InlineDockerfile`, `LabelMap`) in `tests/unit/domain/test_value_objects.py`
- [ ] T005 [P] Write failing unit tests for `SecretRedactor` (sensitive env/label key masking, URL credentials, Bearer/Basic auth, provider token prefixes, JWTs, PEM private keys, and host path sanitization) in `tests/unit/domain/test_redactor.py`
- [ ] T006 [P] Write failing unit tests for bounded pagination slicing, default/max limit enforcement, and invalid offset/limit errors in `tests/unit/domain/test_pagination.py`
- [ ] T007 [P] Write failing unit tests for env-var loading (including `PODMAN_SOCKET_PATH` -> local `unix://` `CONTAINER_HOST` fallback, remote `CONTAINER_HOST` rejection, and `PODMAN_MAX_EXEC_TIMEOUT_SECONDS >= PODMAN_EXEC_TIMEOUT_SECONDS`), default/upper-bound validation, root UID rejection, rootful socket rejection, and remote URI rejection in `tests/unit/application/test_config.py`
- [ ] T008 [P] Write failing unit tests verifying structured JSON logs write exclusively to `sys.stderr` with zero bytes written to `sys.stdout` in `tests/unit/application/test_logging.py`
- [ ] T009 [P] Write failing async unit tests using `httpx.MockTransport` for `PodmanSocketClient` (UDS transport, `/v5.0.0/libpod/info` rootless check, per-category timeouts, cancellation, and HTTP/transport error translation) in `tests/unit/infrastructure/test_podman_client.py`
- [ ] T010 [P] Write failing unit tests for MCP exception-to-`ToolError` conversion (all 14 error codes, `pydantic.ValidationError` -> sanitized `VALIDATION_ERROR`, `retryable` flags, zero stack traces, zero host paths) in `tests/unit/infrastructure/test_mcp_error_handler.py`
- [ ] T010a [P] Write failing async unit tests for `McpProgressReporter` (forwarding `Context.report_progress`, safe no-op when client omits `progressToken`, and non-fatal reporting failure isolation) in `tests/unit/infrastructure/test_mcp_progress.py`

### Implementation for Foundational Phase

- [ ] T011 [P] Implement `DomainError` (`DomainError.code`, `DomainError.message`, `DomainError.hint`) and all 14 domain exception subclasses per `data-model.md` in `src/podman_mcp/domain/exceptions.py`
- [ ] T012 [P] Implement ordered global pre-validation guards (remote host URI, empty/whitespace, wildcard, control char/NUL, dot/path traversal, shell metacharacters) per `data-model.md` in `src/podman_mcp/domain/value_objects/guards.py`
- [ ] T013 [P] Implement identifier value objects (`ContainerName`, `ContainerIdOrName`, `VolumeName`, `NetworkName`, `NetworkIdOrName`) per `data-model.md` in `src/podman_mcp/domain/value_objects/identifiers.py`
- [ ] T014 [P] Implement image value objects (`ImageReference` including Docker Hub/public OCI normalization rule, `ImageIdOrReference`, `ImageBuildTag`, `InlineDockerfile`) per `data-model.md` in `src/podman_mcp/domain/value_objects/images.py`
- [ ] T015 Implement container configuration value objects (`ContainerPath`, `EnvVarKey`, `EnvVarValue`, `CommandArgs`, `PortMapping` (`PortMapping.container_port`, `PortMapping.host_port`, `PortMapping.protocol`, `PortMapping.host_ip`), `VolumeMount` (`VolumeMount.volume_name`, `VolumeMount.target_path`, `VolumeMount.read_only`), and `LabelMap`) per `data-model.md` in `src/podman_mcp/domain/value_objects/container_config.py`
- [ ] T016 [P] Implement `PaginationRequest` (`PaginationRequest.limit`, `PaginationRequest.offset`) and `Page` (`Page.items`, `Page.total`, `Page.limit`, `Page.offset`, `Page.returned`, `Page.has_more`, `Page.next_offset`) per `data-model.md` in `src/podman_mcp/domain/entities/pagination.py` and deterministic pagination service (accepting constructor-injected `default_page_limit`/`max_page_limit`, zero `application` imports) in `src/podman_mcp/domain/services/pagination.py`
- [ ] T017 [P] Implement `SecretRedactor` and host filesystem path sanitizer using Python stdlib `re` in `src/podman_mcp/domain/services/redactor.py`
- [ ] T018 [P] Define shared async protocol `ProgressReporter` in `src/podman_mcp/domain/ports/progress.py`
- [ ] T019 [P] Implement frozen env-var configuration loader (`PODMAN_SOCKET_PATH` with local `unix://` `CONTAINER_HOST` fallback and remote `CONTAINER_HOST` rejection, `PODMAN_API_VERSION`, timeouts including `PODMAN_EXEC_TIMEOUT_SECONDS` and `PODMAN_MAX_EXEC_TIMEOUT_SECONDS`, pagination/log/exec/Dockerfile limits, `PODMAN_MCP_LOG_LEVEL`) and rootless URI/UID/socket validation in `src/podman_mcp/application/config.py`
- [ ] T020 [P] Implement structured JSON logger configured exclusively to `sys.stderr` (blocking `sys.stdout` handlers) in `src/podman_mcp/application/logging.py`
- [ ] T021 Implement Podman Libpod v5 error translator in `src/podman_mcp/infrastructure/podman/exceptions.py` and async UDS `PodmanSocketClient` (`httpx.AsyncHTTPTransport(uds=...)`, socket ownership check, cached `/{api_version}/libpod/info` rootless verification, per-category timeouts, cooperative cancellation) in `src/podman_mcp/infrastructure/podman/client.py`
- [ ] T022 [P] Implement shared Pydantic v2 response and input models (`ToolSuccess[T]`, `ToolError`, `ErrorDetail`, `ErrorCode`, `PaginationSchema`, `PortMappingInput` with `protocol: str = "tcp"`, `VolumeMountInput` — declaring clean JSON Schema base types without pre-handler range/enum/regex rejections so domain validation always returns `ToolError`) per `contracts/error-model.md` and `contracts/mcp-tools.md` in `src/podman_mcp/infrastructure/mcp/schemas/common.py`
- [ ] T023 Implement sanitized MCP exception-to-`ToolError` handler (including `pydantic.ValidationError` -> `VALIDATION_ERROR`) in `src/podman_mcp/infrastructure/mcp/error_handler.py` and MCP `Context.report_progress` adapter implementing `ProgressReporter` in `src/podman_mcp/infrastructure/mcp/progress.py`
- [ ] T024 Create shared async pytest fixtures in `tests/conftest.py` and verify all Phase 2 tests pass

**Checkpoint**: Foundation ready — user story implementation can now begin in priority order or in parallel.

---

## Phase 3: User Story 1 - Manage Local Container Lifecycle (Priority: P1) 🎯 MVP

**Goal**: Enable developers and AI agents to list, create-and-start in detached rootless mode (without auto-pulling missing images), inspect with secret redaction, start, stop (with confirmation), restart, and remove stopped containers (with confirmation) via 7 strongly-typed MCP tools.

**Independent Test**: Invoke `list_containers`, `create_container`, `inspect_container`, `stop_container`, `start_container`, `restart_container`, and `remove_container` against `FakeContainerPort` (and via the MCP server factory), verifying detached creation, missing-local-image rejection, duplicate-name conflict, redacted inspect output, confirmation guardrails, running-container removal rejection, and unavailable/timeout error handling.

### Tests for User Story 1 (TDD — Write First, Ensure They FAIL) ⚠️

- [ ] T025 [P] [US1] Implement in-memory `FakeContainerPort` supporting container CRUD, local image presence checks, and lifecycle state transitions in `tests/fakes/container_fake.py`
- [ ] T026 [P] [US1] Write failing async unit tests (happy path, domain/validation errors, infra/timeout errors) for `ListContainersUseCase`, `CreateContainerUseCase`, `InspectContainerUseCase`, `StartContainerUseCase`, `StopContainerUseCase`, `RestartContainerUseCase`, and `RemoveContainerUseCase` in `tests/unit/domain/test_container_use_cases.py`
- [ ] T027 [P] [US1] Write failing unit tests for Libpod v5 container summary, container details, and `SpecGenerator` payload mappers in `tests/unit/infrastructure/test_podman_mappers.py`
- [ ] T028 [P] [US1] Write failing async unit tests using `httpx.MockTransport` for `PodmanContainerAdapter` lifecycle operations (including `GET /images/{ref}/exists` no-auto-pull guard and `DELETE ?force=false&v=false`) in `tests/unit/infrastructure/test_podman_adapters.py`
- [ ] T029 [P] [US1] Write failing async unit tests (happy path, validation/domain error, infra/timeout error) for `list_containers`, `create_container`, `inspect_container`, `start_container`, `stop_container`, `restart_container`, and `remove_container` MCP tools in `tests/unit/infrastructure/test_mcp_tools.py`
- [ ] T029a [P] [US1] Write failing unit tests for DI container wiring (`application/container.py`), `FastMCP` US1 tool registration (`infrastructure/mcp/server.py`), and `application/main.py` fail-fast startup error handling (structured JSON error on `stderr`, non-zero exit, zero bytes on `stdout`) in `tests/unit/application/test_container.py`

### Implementation for User Story 1

- [ ] T030 [P] [US1] Implement container domain entities (`ContainerState`, `PortBinding` (`PortBinding.host_ip`, `PortBinding.host_port`, `PortBinding.container_port`, `PortBinding.protocol`), `VolumeMountInfo` (`VolumeMountInfo.name`, `VolumeMountInfo.target_path`, `VolumeMountInfo.read_only`), `ContainerNetworkAttachment` (`ContainerNetworkAttachment.network_name`, `ContainerNetworkAttachment.ip_address`, `ContainerNetworkAttachment.aliases`), `ContainerSummary` (`ContainerSummary.id`, `ContainerSummary.short_id`, `ContainerSummary.name`, `ContainerSummary.image`, `ContainerSummary.state`, `ContainerSummary.status`, `ContainerSummary.ports`, `ContainerSummary.created_at`), `ContainerDetails` (`ContainerDetails.id`, `ContainerDetails.short_id`, `ContainerDetails.name`, `ContainerDetails.image`, `ContainerDetails.image_id`, `ContainerDetails.state`, `ContainerDetails.running`, `ContainerDetails.exit_code`, `ContainerDetails.created_at`, `ContainerDetails.started_at`, `ContainerDetails.finished_at`, `ContainerDetails.command`, `ContainerDetails.ports`, `ContainerDetails.env`, `ContainerDetails.volumes`, `ContainerDetails.networks`, `ContainerDetails.labels`, `ContainerDetails.restart_count`, `ContainerDetails.rootless`), and `ContainerCreateSpec` (`ContainerCreateSpec.name`, `ContainerCreateSpec.image`, `ContainerCreateSpec.command`, `ContainerCreateSpec.ports`, `ContainerCreateSpec.env`, `ContainerCreateSpec.volumes`, `ContainerCreateSpec.network`, `ContainerCreateSpec.start`)) per `data-model.md` in `src/podman_mcp/domain/entities/container.py`
- [ ] T031 [US1] Define `ContainerPort` async protocol for listing, local image existence check, creation, inspection, start, stop, restart, and removal in `src/podman_mcp/domain/ports/container_port.py`
- [ ] T032 [P] [US1] Implement `ListContainersUseCase` using `PaginationRequest` and bounded pagination service in `src/podman_mcp/domain/use_cases/containers/list_containers.py`
- [ ] T033 [P] [US1] Implement `CreateContainerUseCase` validating `ContainerCreateSpec`, verifying local image existence (`ImageNotLocalError`), rejecting duplicate names (`ResourceConflictError`), auto-starting in detached rootless mode by default, and performing best-effort rollback removal of the unstarted container if the automatic start step fails in `src/podman_mcp/domain/use_cases/containers/create_container.py`
- [ ] T034 [P] [US1] Implement `InspectContainerUseCase` applying `SecretRedactor` to `ContainerDetails.env`, `ContainerDetails.labels`, and `ContainerDetails.command` per `data-model.md` in `src/podman_mcp/domain/use_cases/containers/inspect_container.py`
- [ ] T035 [P] [US1] Implement `StartContainerUseCase`, `StopContainerUseCase` (`confirm=True` guard and `timeout_seconds` `1..60` validation), `RestartContainerUseCase` (`timeout_seconds` `1..60` validation), and `RemoveContainerUseCase` (`confirm=True` guard and `{RUNNING, PAUSED, RESTARTING}` active-state rejection per `data-model.md` Container Lifecycle State Transitions) in `src/podman_mcp/domain/use_cases/containers/lifecycle.py`
- [ ] T036 [P] [US1] Implement Libpod v5 container JSON-to-entity and `SpecGenerator` mappers (omitting raw host bind paths) in `src/podman_mcp/infrastructure/podman/mappers.py`
- [ ] T037 [US1] Implement `PodmanContainerAdapter` for Libpod v5 container endpoints (`GET /containers/json`, `GET /images/{ref}/exists`, `POST /containers/create`, `GET /containers/{name}/json`, `POST /start`, `POST /stop` and `POST /restart` extending per-request HTTP timeout to `max(default_timeout, timeout_seconds + 5s)`, `DELETE ?force=false&v=false`) in `src/podman_mcp/infrastructure/podman/adapters/container_adapter.py`
- [ ] T038 [P] [US1] Implement Pydantic v2 schemas for the 7 US1 container lifecycle tools per `contracts/mcp-tools.md` in `src/podman_mcp/infrastructure/mcp/schemas/containers.py`
- [ ] T039 [US1] Implement the 7 US1 container lifecycle MCP tools (`list_containers`, `create_container`, `inspect_container`, `start_container`, `stop_container`, `restart_container`, `remove_container`) in `src/podman_mcp/infrastructure/mcp/tools/container_tools.py`
- [ ] T040 [US1] Create `FastMCP` server factory in `src/podman_mcp/infrastructure/mcp/server.py`, DI composition root in `src/podman_mcp/application/container.py`, and `podman-mcp` `stdio` CLI entrypoint in `src/podman_mcp/application/main.py` wiring US1 tools (catching startup `DomainError` from `config.py`, logging structured JSON to `stderr`, and exiting non-zero with zero `stdout` output)

**Checkpoint**: User Story 1 (MVP) is complete and independently runnable/testable with all 7 container lifecycle tools.

---

## Phase 4: User Story 2 - Inspect Logs and Run Commands in Running Containers (Priority: P2)

**Goal**: Enable retrieving bounded, redacted container logs (default 100 lines, capped lines and bytes) and executing non-interactive argv commands inside running containers with exit codes, timeouts, cancellation, and redacted bounded stdout/stderr.

**Independent Test**: Invoke `get_container_logs` (default `tail=100`, invalid `tail <= 0` or `> max_log_lines`, byte-cap truncation, secret redaction) and `exec_container_command` (valid argv command, non-zero exit code, stopped/missing container error, secret redaction, byte-cap truncation, timeout/cancellation) independently against `FakeContainerPort` and stream unit tests.

### Tests for User Story 2 (TDD — Write First, Ensure They FAIL) ⚠️

- [ ] T041 [P] [US2] Extend `FakeContainerPort` with log retrieval and non-interactive command execution simulation in `tests/fakes/container_fake.py`
- [ ] T042 [P] [US2] Write failing async unit tests (happy path, out-of-range `tail`, `stdout`/`stderr` both false, byte-cap truncation, secret redaction, stopped/missing container, timeout/cancellation, infra error) for `GetContainerLogsUseCase` and `ExecContainerCommandUseCase` in `tests/unit/domain/test_container_use_cases.py`
- [ ] T043 [P] [US2] Write failing async unit tests for 8-byte multiplexed Podman stream demuxing, TTY raw stream handling, hard byte-cap truncation, and `asyncio.open_unix_connection` hijacked exec framing in `tests/unit/infrastructure/test_podman_stream.py`
- [ ] T044 [P] [US2] Write failing async unit tests for `PodmanContainerAdapter.get_logs` and `PodmanContainerAdapter.exec_command` (`POST /exec`, hijacked `POST /exec/{id}/start`, `GET /exec/{id}/json`) in `tests/unit/infrastructure/test_podman_adapters.py`
- [ ] T045 [P] [US2] Write failing async unit tests (happy path, validation/state error, infra/timeout error) for `get_container_logs` and `exec_container_command` MCP tools in `tests/unit/infrastructure/test_mcp_tools.py`

### Implementation for User Story 2

- [ ] T046 [P] [US2] Add `ContainerLogResult` (`ContainerLogResult.container`, `ContainerLogResult.lines`, `ContainerLogResult.returned_lines`, `ContainerLogResult.returned_bytes`, `ContainerLogResult.truncated`, `ContainerLogResult.truncation_reason`) and `ExecResult` (`ExecResult.container`, `ExecResult.command`, `ExecResult.exit_code`, `ExecResult.stdout`, `ExecResult.stderr`, `ExecResult.truncated`) per `data-model.md` to `src/podman_mcp/domain/entities/container.py`
- [ ] T047 [US2] Extend `ContainerPort` async protocol with `get_logs` and `exec_command` methods in `src/podman_mcp/domain/ports/container_port.py`
- [ ] T048 [P] [US2] Implement `GetContainerLogsUseCase` (constructor-injected bounds: default `tail=100`, range validation `1..max_log_lines`, `stdout`/`stderr` validation, `max_log_bytes` truncation, and `SecretRedactor` redaction) in `src/podman_mcp/domain/use_cases/containers/get_logs.py`
- [ ] T049 [P] [US2] Implement `ExecContainerCommandUseCase` (validating `CommandArgs`, `EnvVarKey`/`EnvVarValue`, `ContainerPath`, running-state guard, constructor-injected `1..max_exec_timeout_seconds` timeout bounds and default `exec_timeout_seconds`, `max_exec_output_bytes` truncation, and `SecretRedactor` redaction) in `src/podman_mcp/domain/use_cases/containers/exec_command.py`
- [ ] T050 [P] [US2] Implement 8-byte multiplexed stream demuxer and stdlib `asyncio.open_unix_connection` hijacked UDS exec reader honoring per-call `timeout_seconds`, byte-cap, and cooperative cancellation in `src/podman_mcp/infrastructure/podman/stream.py`
- [ ] T051 [US2] Extend `PodmanContainerAdapter` with `get_logs` (`GET /containers/{name}/logs`) and `exec_command` (`POST /containers/{name}/exec`, hijacked `POST /exec/{id}/start` passing effective per-call `timeout_seconds`, `GET /exec/{id}/json`) in `src/podman_mcp/infrastructure/podman/adapters/container_adapter.py`
- [ ] T052 [US2] Add Pydantic v2 schemas for `get_container_logs` and `exec_container_command` in `src/podman_mcp/infrastructure/mcp/schemas/containers.py`, register both tools in `src/podman_mcp/infrastructure/mcp/tools/container_tools.py`, and wire them in `src/podman_mcp/infrastructure/mcp/server.py` and `src/podman_mcp/application/container.py`

**Checkpoint**: User Stories 1 and 2 (all 9 container tools) are independently functional and tested.

---

## Phase 5: User Story 3 - Manage Local Images (List, Pull, Build Inline, Inspect, Remove) (Priority: P2)

**Goal**: Enable listing, inspecting (redacted), pulling from Docker Hub and public OCI registries with MCP progress updates, building from inline Dockerfile content in an isolated in-memory tar context with duplicate-tag protection and progress updates, and removing unused images with explicit confirmation.

**Independent Test**: Invoke `list_images`, `inspect_image`, `pull_image`, `build_image`, and `remove_image` against `FakeImagePort` and `httpx.MockTransport`, verifying Docker Hub reference normalization, in-memory tar archive creation, duplicate tag `RESOURCE_CONFLICT`, sanitized `BUILD_FAILED`, in-use `RESOURCE_IN_USE`, confirmation guardrails, and progress notification callbacks.

### Tests for User Story 3 (TDD — Write First, Ensure They FAIL) ⚠️

- [ ] T053 [P] [US3] Implement in-memory `FakeImagePort` (list, inspect, exists, pull with progress notifications, inline build with duplicate-tag/failure simulation, non-forced remove with in-use check) in `tests/fakes/image_fake.py`
- [ ] T054 [P] [US3] Write failing async unit tests (happy path, Docker Hub/OCI normalization, duplicate tag conflict, invalid Dockerfile, sanitized build failure, in-use/unconfirmed removal, progress reporting, timeout/cancellation, infra error) for all 5 image use cases in `tests/unit/domain/test_image_use_cases.py`
- [ ] T055 [P] [US3] Write failing unit tests for in-memory single-entry `Dockerfile` tar builder (zero host temp files, UTF-8 encoding, exact archive contents) in `tests/unit/infrastructure/test_podman_stream.py`
- [ ] T056 [P] [US3] Write failing unit tests for Libpod v5 image summary and inspect JSON mappers in `tests/unit/infrastructure/test_podman_mappers.py`
- [ ] T057 [P] [US3] Write failing async unit tests using `httpx.MockTransport` for `PodmanImageAdapter` (list, inspect, exists, NDJSON streaming pull/build with progress and sanitized `BuildFailedError`, `DELETE ?force=false`) in `tests/unit/infrastructure/test_podman_adapters.py`
- [ ] T058 [P] [US3] Write failing async unit tests (happy path, domain/validation error, infra/timeout error) for `list_images`, `inspect_image`, `pull_image`, `build_image`, and `remove_image` MCP tools in `tests/unit/infrastructure/test_mcp_tools.py`

### Implementation for User Story 3

- [ ] T059 [P] [US3] Implement image domain entities (`ImageSummary` (`ImageSummary.id`, `ImageSummary.short_id`, `ImageSummary.repo_tags`, `ImageSummary.size_bytes`, `ImageSummary.created_at`), `ImageDetails` (`ImageDetails.id`, `ImageDetails.short_id`, `ImageDetails.repo_tags`, `ImageDetails.repo_digests`, `ImageDetails.size_bytes`, `ImageDetails.created_at`, `ImageDetails.architecture`, `ImageDetails.os`, `ImageDetails.entrypoint`, `ImageDetails.cmd`, `ImageDetails.exposed_ports`, `ImageDetails.env`, `ImageDetails.labels`), `PullImageResult` (`PullImageResult.id`, `PullImageResult.short_id`, `PullImageResult.reference`, `PullImageResult.normalized_reference`), and `BuildImageResult` (`BuildImageResult.id`, `BuildImageResult.short_id`, `BuildImageResult.name`, `BuildImageResult.tag`, `BuildImageResult.reference`)) per `data-model.md` in `src/podman_mcp/domain/entities/image.py`
- [ ] T060 [US3] Define `ImagePort` async protocol in `src/podman_mcp/domain/ports/image_port.py`
- [ ] T061 [P] [US3] Implement `ListImagesUseCase` in `src/podman_mcp/domain/use_cases/images/list_images.py` and `InspectImageUseCase` (redacting `ImageDetails.env`, `ImageDetails.labels`, `ImageDetails.entrypoint`, and `ImageDetails.cmd` via `SecretRedactor` per `data-model.md`) in `src/podman_mcp/domain/use_cases/images/inspect_image.py`
- [ ] T062 [P] [US3] Implement `PullImageUseCase` validating `ImageReference`, normalizing unqualified Docker Hub references per `data-model.md`, and emitting progress via `ProgressReporter` in `src/podman_mcp/domain/use_cases/images/pull_image.py`
- [ ] T063 [P] [US3] Implement `BuildImageUseCase` validating `ImageBuildTag` and `InlineDockerfile` per `data-model.md`, pre-checking duplicate tag conflict (`ResourceConflictError`), redacting/sanitizing `BuildFailedError` (capped at 4 KiB tail), and emitting progress via `ProgressReporter` in `src/podman_mcp/domain/use_cases/images/build_image.py`
- [ ] T064 [P] [US3] Implement `RemoveImageUseCase` validating `ImageIdOrReference`, enforcing `confirm=True`, and propagating `ResourceInUseError` in `src/podman_mcp/domain/use_cases/images/remove_image.py`
- [ ] T065 [P] [US3] Add stdlib `io.BytesIO`/`tarfile` in-memory `Dockerfile` tar builder to `src/podman_mcp/infrastructure/podman/stream.py` and Libpod v5 image JSON mappers to `src/podman_mcp/infrastructure/podman/mappers.py`
- [ ] T066 [US3] Implement `PodmanImageAdapter` for Libpod v5 image endpoints (`GET /images/json`, `GET /images/{name}/exists`, `GET /images/{name}/json`, NDJSON streaming `POST /images/pull`, NDJSON streaming `POST /build` truncating build failure detail to a 4 KiB tail, `DELETE /images/{name}?force=false`) in `src/podman_mcp/infrastructure/podman/adapters/image_adapter.py`
- [ ] T067 [P] [US3] Implement Pydantic v2 schemas for the 5 image tools per `contracts/mcp-tools.md` in `src/podman_mcp/infrastructure/mcp/schemas/images.py`
- [ ] T068 [US3] Implement the 5 image MCP tools (`list_images`, `inspect_image`, `pull_image`, `build_image`, `remove_image` wired with `McpProgressReporter`) in `src/podman_mcp/infrastructure/mcp/tools/image_tools.py` and register them in `src/podman_mcp/infrastructure/mcp/server.py` and `src/podman_mcp/application/container.py`

**Checkpoint**: User Stories 1, 2, and 3 (14 tools) are independently functional and tested.

---

## Phase 6: User Story 4 - Manage Local Volumes and Networks (Priority: P3)

**Goal**: Enable listing, inspecting (without exposing raw host mountpoint paths), creating (with unique name enforcement), and removing (with explicit confirmation and in-use protection) local rootless Podman volumes and networks.

**Independent Test**: Invoke `list_volumes`, `inspect_volume`, `create_volume`, `remove_volume`, `list_networks`, `inspect_network`, `create_network`, and `remove_network` against `FakeVolumePort` and `FakeNetworkPort`, verifying bounded pagination, duplicate-name `RESOURCE_CONFLICT`, in-use `RESOURCE_IN_USE`, host-path omission, redaction, and confirmation guardrails.

### Tests for User Story 4 (TDD — Write First, Ensure They FAIL) ⚠️

- [ ] T069 [P] [US4] Implement in-memory `FakeVolumePort` in `tests/fakes/volume_fake.py` and `FakeNetworkPort` in `tests/fakes/network_fake.py`
- [ ] T070 [P] [US4] Write failing async unit tests (happy path, duplicate name conflict, missing volume, in-use/unconfirmed removal, label/option redaction, infra/timeout error) for all 4 volume use cases in `tests/unit/domain/test_volume_use_cases.py`
- [ ] T071 [P] [US4] Write failing async unit tests (happy path, duplicate name conflict, missing network, in-use/unconfirmed removal, label/option redaction, infra/timeout error) for all 4 network use cases in `tests/unit/domain/test_network_use_cases.py`
- [ ] T072 [P] [US4] Write failing unit tests for Libpod v5 volume and network JSON mappers (verifying host `Mountpoint` exclusion) in `tests/unit/infrastructure/test_podman_mappers.py`
- [ ] T073 [P] [US4] Write failing async unit tests using `httpx.MockTransport` for `PodmanVolumeAdapter` and `PodmanNetworkAdapter` (duplicate pre-check/409, `DELETE ?force=false`, in-use 409) in `tests/unit/infrastructure/test_podman_adapters.py`
- [ ] T074 [P] [US4] Write failing async unit tests (happy path, domain/validation error, infra/timeout error) for `list_volumes`, `inspect_volume`, `create_volume`, `remove_volume`, `list_networks`, `inspect_network`, `create_network`, and `remove_network` MCP tools in `tests/unit/infrastructure/test_mcp_tools.py`

### Implementation for User Story 4

- [ ] T075 [P] [US4] Implement volume domain entities (`VolumeSummary` (`VolumeSummary.name`, `VolumeSummary.driver`, `VolumeSummary.scope`, `VolumeSummary.anonymous`, `VolumeSummary.created_at`) and `VolumeDetails` (`VolumeDetails.name`, `VolumeDetails.driver`, `VolumeDetails.scope`, `VolumeDetails.anonymous`, `VolumeDetails.labels`, `VolumeDetails.options`, `VolumeDetails.created_at`)) per `data-model.md` (omitting raw host `Mountpoint`) in `src/podman_mcp/domain/entities/volume.py`
- [ ] T076 [P] [US4] Implement network domain entities (`NetworkSubnet` (`NetworkSubnet.subnet`, `NetworkSubnet.gateway`), `NetworkSummary` (`NetworkSummary.id`, `NetworkSummary.name`, `NetworkSummary.driver`, `NetworkSummary.subnets`, `NetworkSummary.internal`, `NetworkSummary.dns_enabled`, `NetworkSummary.created_at`), and `NetworkDetails` (`NetworkDetails.labels`, `NetworkDetails.options`, `NetworkDetails.ipv6_enabled`)) per `data-model.md` in `src/podman_mcp/domain/entities/network.py`
- [ ] T077 [US4] Define `VolumePort` async protocol in `src/podman_mcp/domain/ports/volume_port.py` and `NetworkPort` async protocol in `src/podman_mcp/domain/ports/network_port.py`
- [ ] T078 [P] [US4] Implement volume use cases: `ListVolumesUseCase` in `src/podman_mcp/domain/use_cases/volumes/list_volumes.py`, `InspectVolumeUseCase` (redacting `VolumeDetails.labels` and `VolumeDetails.options` per `data-model.md`) in `src/podman_mcp/domain/use_cases/volumes/inspect_volume.py`, `CreateVolumeUseCase` in `src/podman_mcp/domain/use_cases/volumes/create_volume.py`, and `RemoveVolumeUseCase` (`confirm=True` guard) in `src/podman_mcp/domain/use_cases/volumes/remove_volume.py`
- [ ] T079 [P] [US4] Implement network use cases: `ListNetworksUseCase` in `src/podman_mcp/domain/use_cases/networks/list_networks.py`, `InspectNetworkUseCase` (redacting `NetworkDetails.labels` and `NetworkDetails.options` per `data-model.md`) in `src/podman_mcp/domain/use_cases/networks/inspect_network.py`, `CreateNetworkUseCase` in `src/podman_mcp/domain/use_cases/networks/create_network.py`, and `RemoveNetworkUseCase` (`confirm=True` guard) in `src/podman_mcp/domain/use_cases/networks/remove_network.py`
- [ ] T080 [US4] Add Libpod v5 volume and network JSON mappers to `src/podman_mcp/infrastructure/podman/mappers.py`, and implement `PodmanVolumeAdapter` in `src/podman_mcp/infrastructure/podman/adapters/volume_adapter.py` and `PodmanNetworkAdapter` in `src/podman_mcp/infrastructure/podman/adapters/network_adapter.py`
- [ ] T081 [P] [US4] Implement Pydantic v2 schemas for volumes in `src/podman_mcp/infrastructure/mcp/schemas/volumes.py` and networks in `src/podman_mcp/infrastructure/mcp/schemas/networks.py` per `contracts/mcp-tools.md`
- [ ] T082 [US4] Implement the 4 volume MCP tools in `src/podman_mcp/infrastructure/mcp/tools/volume_tools.py` and 4 network MCP tools in `src/podman_mcp/infrastructure/mcp/tools/network_tools.py`, and wire all 22 tools in `src/podman_mcp/infrastructure/mcp/server.py` and `src/podman_mcp/application/container.py`

**Checkpoint**: All 22 MCP tools across containers, images, volumes, and networks are implemented and independently unit-tested.

---

## Phase 7: User Story 5 - Enforce Stable Contracts and Safety Guardrails for AI Agents (Priority: P3)

**Goal**: Machine-verify that all 22 MCP tools expose stable, strongly-typed English contracts, enforce safety guardrails uniformly (wildcards, traversal, shell metacharacters, remote hosts, destructive confirmation, unavailable Podman without stack traces or host paths), obey strict hexagonal import boundaries, and run concurrently without blocking.

**Independent Test**: Run `tests/contract/test_mcp_contracts.py`, `tests/architecture/test_hexagonal_boundaries.py`, and `tests/unit/infrastructure/test_concurrency_and_cancellation.py` in complete isolation from a live Podman daemon and confirm 100% pass rate.

### Verification Suites & Hardening for User Story 5

- [ ] T083 [P] [US5] Write contract verification suite checking all 22 registered `FastMCP` tools (exact tool names, English JSON schemas/descriptions, `ToolSuccess`/`ToolError` envelopes via `FastMCP` tool invocation including out-of-range/invalid inputs `tail=0`/`limit=999`/`host_port=0`/`protocol="icmp"`, mandatory `confirm=true` on all 5 destructive tools, wildcard/traversal/shell-metacharacter/remote-host rejection across all identifier inputs, and sanitized `PODMAN_UNAVAILABLE` responses across all 22 tools) in `tests/contract/test_mcp_contracts.py`
- [ ] T084 [P] [US5] Write AST-based hexagonal boundary and safe-execution test suite verifying `domain` imports zero third-party/`infrastructure`/`application` modules, `infrastructure` imports zero `application` modules, and `src/podman_mcp/` contains zero `subprocess`, `os.system`, or `shell=True` usage in `tests/architecture/test_hexagonal_boundaries.py`
- [ ] T085 [P] [US5] Write async concurrency and cooperative cancellation tests verifying `list_containers` completes independently while `pull_image` or `build_image` is in flight, and verifying client cancellation (`OPERATION_CANCELLED`) and timeout (`OPERATION_TIMEOUT`) behavior in `tests/unit/infrastructure/test_concurrency_and_cancellation.py`
- [ ] T086 [US5] Audit and remediate any schema, error-sanitization, confirmation, or boundary discrepancies surfaced by `T083`–`T085` across `src/podman_mcp/infrastructure/mcp/` and `src/podman_mcp/domain/` until all contract, architecture, and concurrency tests pass

**Checkpoint**: All 5 user stories and all contract, security, concurrency, and architectural invariants are verified.

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: Live rootless Podman integration test suite, developer documentation, and full Constitutional Quality Gate verification.

- [ ] T087 [P] Write `@pytest.mark.integration` E2E test suite executing Quickstart Scenarios A and B against a live local rootless Podman socket, including `< 2s` elapsed-time assertions for standard read/lifecycle operations (`SC-005`), in `tests/integration/test_podman_live.py`
- [ ] T088 [P] Write concise English documentation (prerequisites, `uv` setup, env-var table, MCP `stdio` client configuration snippet, 22-tool catalog summary, quality gates) in `README.md`
- [ ] T089 Run all four Constitutional Quality Gates (`uv run ruff check src tests`, `uv run ruff format --check src tests`, `uv run mypy --strict src tests`, `uv run pytest -m "not integration"`) and verify every scenario and requirement in `specs/001-podman-resource-management/quickstart.md`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — starts immediately.
- **Foundational (Phase 2)**: Depends on Phase 1 completion — **BLOCKS** all user stories (`US1`–`US5`).
- **User Story 1 (Phase 3 — P1 MVP)**: Depends on Phase 2 completion. Establishes `server.py`, `application/container.py`, `application/main.py`, and `container_adapter.py`.
- **User Story 2 (Phase 4 — P2)**: Depends on Phase 3 (`ContainerPort`, `container.py`, `container_adapter.py`, `container_tools.py`).
- **User Story 3 (Phase 5 — P2)**: Depends on Phase 2 completion (can run in parallel with US1/US2 for domain + adapter + schemas; final server registration in `T068` integrates with `server.py`/`container.py`).
- **User Story 4 (Phase 6 — P3)**: Depends on Phase 2 completion (can run in parallel with US2/US3 for domain + adapters + schemas; final server registration in `T082` integrates with `server.py`/`container.py`).
- **User Story 5 (Phase 7 — P3)**: Depends on Phases 3–6 so contract, concurrency, and architecture tests validate all 22 registered tools.
- **Polish (Phase 8)**: Depends on Phase 7 completion.

### Within Each User Story (Strict TDD Order)

1. Write failing unit tests with in-memory fakes first (`Red`).
2. Implement domain entities and ports.
3. Implement domain use cases.
4. Implement Podman infrastructure mappers, streams, and adapters.
5. Implement MCP Pydantic schemas, tools, and composition root wiring (`Green`).
6. Refactor while keeping tests, `ruff`, and `mypy --strict` green (`Refactor`).

### Parallel Opportunities

- **Phase 2**: Tests `T004`–`T010a` can all be authored in parallel; implementation modules `T011`–`T014`, `T016`–`T020`, and `T022` touch independent files and can run concurrently.
- **Phase 3 (US1)**: Tests `T025`–`T029a` run in parallel; use cases `T032`–`T035`, `T036`, and `T038` run in parallel once `T030`–`T031` finish.
- **Phase 4 (US2)**: Tests `T041`–`T045` run in parallel; `T046` and `T050` run in parallel, followed by `T048` and `T049` in parallel.
- **Phase 5 (US3)**: Tests `T053`–`T058` run in parallel; use cases `T061`–`T064`, `T065`, and `T067` run in parallel once `T059`–`T060` finish.
- **Phase 6 (US4)**: Volume and Network tracks (`T075`/`T076`, `T078`/`T079`, `T081`) run completely in parallel.
- **Phase 7 (US5)**: `T083`, `T084`, and `T085` run in parallel.
- **Phase 8 (Polish)**: `T087` and `T088` run in parallel prior to final gate verification `T089`.

---

## Parallel Example: User Story 1 (MVP)

```bash
# Write all failing US1 TDD tests in parallel:
Task: "T025 [US1] Implement FakeContainerPort in tests/fakes/container_fake.py"
Task: "T026 [US1] Write container use case unit tests in tests/unit/domain/test_container_use_cases.py"
Task: "T027 [US1] Write container mapper unit tests in tests/unit/infrastructure/test_podman_mappers.py"
Task: "T028 [US1] Write PodmanContainerAdapter tests in tests/unit/infrastructure/test_podman_adapters.py"
Task: "T029 [US1] Write US1 MCP tool tests in tests/unit/infrastructure/test_mcp_tools.py"
Task: "T029a [US1] Write DI container, FastMCP registration, and fail-fast startup tests in tests/unit/application/test_container.py"

# After T030 & T031, implement all US1 use cases, mappers, and schemas in parallel:
Task: "T032 [US1] Implement ListContainersUseCase in src/podman_mcp/domain/use_cases/containers/list_containers.py"
Task: "T033 [US1] Implement CreateContainerUseCase in src/podman_mcp/domain/use_cases/containers/create_container.py"
Task: "T034 [US1] Implement InspectContainerUseCase in src/podman_mcp/domain/use_cases/containers/inspect_container.py"
Task: "T035 [US1] Implement lifecycle use cases in src/podman_mcp/domain/use_cases/containers/lifecycle.py"
Task: "T036 [US1] Implement container mappers in src/podman_mcp/infrastructure/podman/mappers.py"
Task: "T038 [US1] Implement container MCP schemas in src/podman_mcp/infrastructure/mcp/schemas/containers.py"
```

---

## Parallel Example: User Story 4 (Volumes & Networks)

```bash
# Implement volume and network domain models and use cases simultaneously:
Task: "T075 [US4] Implement volume entities in src/podman_mcp/domain/entities/volume.py"
Task: "T076 [US4] Implement network entities in src/podman_mcp/domain/entities/network.py"
Task: "T078 [US4] Implement volume use cases in src/podman_mcp/domain/use_cases/volumes/"
Task: "T079 [US4] Implement network use cases in src/podman_mcp/domain/use_cases/networks/"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete **Phase 1: Setup** (`T001`–`T003`).
2. Complete **Phase 2: Foundational** (`T004`–`T024`).
3. Complete **Phase 3: User Story 1** (`T025`–`T040`).
4. **STOP and VALIDATE**: Run `ruff`, `mypy --strict`, and `pytest -m "not integration"` to verify the 7 core container lifecycle tools end-to-end.

### Incremental Delivery

1. Setup + Foundational → Hexagonal core, rootless UDS client, redaction, pagination, and config ready.
2. Add **US1** (`T025`–`T040`) → MVP with 7 container lifecycle tools + runnable `podman-mcp` `stdio` server.
3. Add **US2** (`T041`–`T052`) → Bounded logs and non-interactive exec (9 total tools).
4. Add **US3** (`T053`–`T068`) → Full image management including Docker Hub/OCI pulls and inline Dockerfile builds with progress notifications (14 total tools).
5. Add **US4** (`T069`–`T082`) → Full volume and network management (all 22 tools complete).
6. Add **US5** (`T083`–`T086`) → Automated contract, AST architecture boundary, and concurrency verification across all 22 tools.
7. Complete **Phase 8** (`T087`–`T089`) → Live rootless Podman integration suite, `README.md`, and final quality gate sign-off.

---

## Notes

- Every task strictly follows `- [ ] TXXX [P?] [Story?] Description with exact file path`.
- All domain value objects and constrained entity fields resolve canonically to `data-model.md`.
- Never write logs to `stdout`, never invoke CLI subprocesses or `shell=True`, never pass `force=true` on deletions, and never skip `confirm=True` checks on destructive operations.
- Run `uv run ruff check src tests && uv run mypy --strict src tests && uv run pytest -m "not integration"` at each phase checkpoint.
