# Data Model: Podman MCP Server v0 — Local Resource Management

**Feature**: `001-podman-resource-management`  
**Date**: 2026-12-24  
**Layer**: `domain` (pure Python stdlib `dataclasses`, `enum`, `re`, `datetime`; zero external dependencies)

## 1. Value Objects & Strict Allowlist Validation Rules

All user-supplied identifiers and configuration inputs are wrapped in immutable, self-validating value objects in `domain/value_objects/`. Validation runs **before** any Podman port is invoked (FR-005).

### Global Pre-Validation Guards (Applied to All Identifiers, Paths, and Keys)

Before type-specific allowlist matching, every identifier, path, and key string (`ContainerName`, `ContainerIdOrName`, `VolumeName`, `NetworkName`, `NetworkIdOrName`, `ImageReference`, `ImageIdOrReference`, `ImageBuildTag`, `EnvVarKey`, `LabelMap` keys, and `ContainerPath`) is checked in this exact order on the full string (with exact `"/"` permitted for `ContainerPath`). Structured payload value objects (`CommandArgs`, `EnvVarValue`, `InlineDockerfile`) are never shell-interpolated on the host and enforce the payload-specific NUL-byte, size, and structural rules in the table below:
1. **Remote host URI rejection**: If the value contains a remote URI scheme (`ssh://`, `podman+ssh://`, `tcp://`, `http://`, `https://`, `unix://`) or remote `user@host:` syntax -> raise `RemoteHostUnsupportedError` (`REMOTE_HOST_UNSUPPORTED`).
2. **Empty / whitespace rejection**: If empty (`""`) or contains leading/trailing/embedded whitespace -> raise `ValidationError`.
3. **Wildcard rejection**: If `*` or `?` appears anywhere -> raise `ValidationError` ("Wildcards are prohibited; provide an exact resource identifier.").
4. **Control character & NUL rejection**: If any character matches `[\x00-\x1f\x7f]` -> raise `ValidationError`.
5. **Path traversal & standalone dot rejection**: If value equals `.` or `..`, or contains `..` -> raise `ValidationError`.
6. **Shell metacharacter rejection**: If any character in `` ; | & $ ` ( ) { } [ ] < > \ ' " ! ~ `` appears -> raise `ValidationError`.

### Type-Specific Value Objects

| Value Object | Allowed Syntax / Rules | Examples (Valid / Invalid) |
|---|---|---|
| `ContainerName` | `^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$` (no `..`) | Valid: `app`, `postgres-dev`, `web_1.local`<br>Invalid: `""`, `.`, `..`, `app*`, `-leading`, `a;rm` |
| `ContainerIdOrName` | Matches `ContainerName` OR hex ID `^[a-fA-F0-9]{12,64}$` | Valid: `app`, `9f86d081884c`<br>Invalid: `app*`, `../etc`, `tcp://host` |
| `VolumeName` | `^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$` (no `..`) | Valid: `pg_data`, `cache-v1`<br>Invalid: `data*`, `/host/path`, `..` |
| `NetworkName` | `^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$` (no `..`) | Valid: `dev-net`, `backend_net`<br>Invalid: `net?`, `ssh://remote/net` |
| `NetworkIdOrName` | Matches `NetworkName` OR hex ID `^[a-fA-F0-9]{12,64}$` | Valid: `dev-net`, `a1b2c3d4e5f6` |
| `ImageReference` | OCI image reference grammar: optional registry host `[a-zA-Z0-9.-]+(:port)?/`, repository path `[a-z0-9]+([._-][a-z0-9]+)*(/[a-z0-9]+([._-][a-z0-9]+)*)*`, optional `:tag` (`[a-zA-Z0-9_][a-zA-Z0-9._-]{0,127}`), optional `@sha256:[a-f0-9]{64}`. Max length 256. No `..`, no wildcards, no URI schemes. | Valid: `postgres:15`, `bitnami/postgresql:15.4`, `ghcr.io/org/app:v1.0`, `alpine`<br>Invalid: `postgres:*`, `http://ghcr.io/app`, `../alpine` |
| `ImageIdOrReference` | Matches `ImageReference` OR `^(sha256:)?[a-fA-F0-9]{12,64}$` | Valid: `postgres:15`, `sha256:abcdef...` |
| `ImageBuildTag` | Strict `name:tag` (no `@sha256:` digest): repository + explicit `:` + valid tag (`[a-zA-Z0-9_][a-zA-Z0-9._-]{0,127}`), max length 256. | Valid: `app:v1`, `local/api:dev-1`<br>Invalid: `app` (missing tag), `app:*`, `app@sha256:...` |
| `ContainerPath` | Absolute container path starting with `/` (including `"/"`), length `1..1024`, no whitespace, no wildcards, no NUL/control chars, no `..` sequences, no shell metacharacters. | Valid: `/`, `/var/lib/postgresql/data`, `/app`<br>Invalid: `relative/path`, `/app/../etc` |
| `EnvVarKey` | `^[A-Za-z_][A-Za-z0-9_]{0,127}$` | Valid: `POSTGRES_USER`, `APP_ENV`<br>Invalid: `1BAD`, `KEY=VAL`, `A;B` |
| `EnvVarValue` | String without NUL bytes (`\x00`), max 16 KiB per value. | Valid: `dev`, `5432`<br>Invalid: `val\x00bad` |
| `CommandArgs` | Non-empty `tuple[str, ...]` (1..128 elements), each element non-empty, no NUL bytes (`\x00`), max 4 KiB per arg. Passed directly as OCI `Cmd` array (never shell-interpolated). | Valid: `("echo", "Hello, world!")`, `("pg_isready", "-U", "postgres")`<br>Invalid: `()` |
| `PortMapping` | `container_port`: `1..65535`, `host_port`: `1..65535` (host unprivileged port policy is enforced by rootless Podman at runtime), `protocol`: `Literal["tcp", "udp"]` (default `"tcp"`), `host_ip`: valid IPv4/IPv6 literal parsed via `ipaddress.ip_address` (default `"127.0.0.1"`). | Valid: `127.0.0.1:5432->5432/tcp`<br>Invalid: `port=0`, `port=70000`, `protocol="icmp"`, `host_ip="not-an-ip"` |
| `VolumeMount` | Named volume attachment only in v0: `volume_name: VolumeName`, `target_path: ContainerPath`, `read_only: bool = False`. | Valid: `pg_data -> /var/lib/postgresql/data (rw)`<br>Invalid: `/etc/passwd -> /data` (host bind path rejected) |
| `InlineDockerfile` | Non-empty UTF-8 string after `.strip()`, no NUL bytes, max `max_dockerfile_bytes` (default `262144` bytes / 256 KiB), must contain at least one `FROM` instruction (case-insensitive directive line) so obviously malformed content fails fast with an actionable error. | Valid: `"FROM alpine:3.20\nRUN echo ok\n"`<br>Invalid: `""`, `"   "`, `"INVALID_ONLY"` |
| `LabelMap` | Mapping of validated label keys (`^[a-zA-Z0-9][a-zA-Z0-9._/-]{0,127}$`, no `..`) to values without control chars (max 1 KiB per value, max 64 entries). | Valid: `{"env": "dev", "com.example.team": "core"}` |

### Image Reference Normalization Rule (FR-021)

When pulling an image from a public registry (`PullImageUseCase`):
- Single-segment name without registry host (e.g., `postgres:15` or `alpine`) -> normalized to `docker.io/library/postgres:15` (or `docker.io/library/alpine:latest` if tag omitted).
- Two-segment namespace/repo without registry host (e.g., `bitnami/postgresql:15.4`, where first segment has no `.`, no `:`, and is not `localhost`) -> normalized to `docker.io/bitnami/postgresql:15.4`.
- Explicit registry host (e.g., `ghcr.io/org/app:v1.0`, `quay.io/containers/podman:latest`, `docker.io/library/nginx:alpine`) -> preserved as-is (appending `:latest` only if neither tag nor digest is present).

---

## 2. Core Domain Entities

All entities are immutable `@dataclass(frozen=True, slots=True)` records in `domain/entities/`.

### 2.1 Container Entities

#### `ContainerState` (Enum)
- `CREATED = "created"`
- `RUNNING = "running"`
- `PAUSED = "paused"`
- `RESTARTING = "restarting"`
- `EXITED = "exited"`
- `STOPPED = "stopped"`
- `DEAD = "dead"`
- `UNKNOWN = "unknown"`

#### `PortBinding`
| Field | Type | Description |
|---|---|---|
| `host_ip` | `str` | Host bind IP (e.g., `"127.0.0.1"`, `"0.0.0.0"`) |
| `host_port` | `int` | Published host port |
| `container_port` | `int` | Exposed container port |
| `protocol` | `str` | `"tcp"` or `"udp"` |

#### `VolumeMountInfo`
| Field | Type | Description |
|---|---|---|
| `name` | `str` | Named Podman volume name (no raw host paths) |
| `target_path` | `str` | Absolute container mount path |
| `read_only` | `bool` | Whether the mount is read-only |

#### `ContainerNetworkAttachment`
| Field | Type | Description |
|---|---|---|
| `network_name` | `str` | Attached Podman network name |
| `ip_address` | `str \| None` | Assigned container IP address (if running/assigned) |
| `aliases` | `tuple[str, ...]` | Container DNS aliases on this network |

#### `ContainerSummary` (List View — FR-010)
| Field | Type | Description |
|---|---|---|
| `id` | `str` | Full container ID |
| `short_id` | `str` | First 12 characters of ID |
| `name` | `str` | Exact container name (leading `/` stripped) |
| `image` | `str` | Source image reference |
| `state` | `ContainerState` | Normalized lifecycle state |
| `status` | `str` | Human-readable status text (e.g., `"Up 2 minutes"`) |
| `ports` | `tuple[PortBinding, ...]` | Published port mappings |
| `created_at` | `datetime` | UTC creation timestamp |

#### `ContainerDetails` (Inspect View — FR-014, FR-007)
| Field | Type | Description |
|---|---|---|
| `id` | `str` | Full container ID |
| `short_id` | `str` | 12-char short ID |
| `name` | `str` | Exact container name |
| `image` | `str` | Source image name/reference |
| `image_id` | `str` | Resolved local image ID |
| `state` | `ContainerState` | Normalized lifecycle state |
| `running` | `bool` | Whether container process is currently active |
| `exit_code` | `int \| None` | Last exit code (if exited/stopped) |
| `created_at` | `datetime` | UTC creation timestamp |
| `started_at` | `datetime \| None` | Last start timestamp |
| `finished_at` | `datetime \| None` | Last stop/exit timestamp |
| `command` | `tuple[str, ...]` | Container command/entrypoint arguments (**redacted** via `SecretRedactor`) |
| `ports` | `tuple[PortBinding, ...]` | Port bindings |
| `env` | `dict[str, str]` | Environment variables (**redacted** via `SecretRedactor`) |
| `volumes` | `tuple[VolumeMountInfo, ...]` | Attached named volumes (`name`, `target_path`, `read_only` — no raw host paths) |
| `networks` | `tuple[ContainerNetworkAttachment, ...]` | Connected networks (`network_name`, `ip_address`, `aliases`) |
| `labels` | `dict[str, str]` | Container labels (**redacted** via `SecretRedactor`) |
| `restart_count` | `int` | Number of restarts |
| `rootless` | `bool` | Confirmed rootless execution mode (`True`) |

#### `ContainerCreateSpec` (Input to `ContainerPort.create`)
| Field | Type | Description |
|---|---|---|
| `name` | `ContainerName` | Mandatory unique validated container name |
| `image` | `ImageReference` | Mandatory locally existing image reference |
| `command` | `CommandArgs \| None` | Optional explicit argv array |
| `ports` | `tuple[PortMapping, ...]` | Optional published port mappings |
| `env` | `dict[str, str]` | Optional validated environment variables |
| `volumes` | `tuple[VolumeMount, ...]` | Optional named volume mounts |
| `network` | `NetworkName \| None` | Optional network attachment |
| `start` | `bool` | Default `True` (detached background rootless mode) |

#### `ContainerLogResult` (FR-018)
| Field | Type | Description |
|---|---|---|
| `container` | `str` | Resolved container name |
| `lines` | `tuple[str, ...]` | Redacted log lines (up to `tail` and `max_log_bytes`) |
| `returned_lines` | `int` | Count of lines returned |
| `returned_bytes` | `int` | UTF-8 byte length of returned log content |
| `truncated` | `bool` | `True` if capped by `max_log_bytes` |
| `truncation_reason` | `str \| None` | Clear English note when truncated |

#### `ExecResult` (FR-017)
| Field | Type | Description |
|---|---|---|
| `container` | `str` | Resolved container name |
| `command` | `tuple[str, ...]` | Executed argv array |
| `exit_code` | `int` | Process exit status from `/libpod/exec/{id}/json` |
| `stdout` | `str` | Redacted, byte-capped standard output |
| `stderr` | `str` | Redacted, byte-capped standard error |
| `truncated` | `bool` | `True` if stdout or stderr hit byte cap |

---

### 2.2 Image Entities

#### `ImageSummary` (List View — FR-019)
| Field | Type | Description |
|---|---|---|
| `id` | `str` | Full image ID |
| `short_id` | `str` | 12-char short ID |
| `repo_tags` | `tuple[str, ...]` | Repository:tag references |
| `size_bytes` | `int` | Image size in bytes |
| `created_at` | `datetime` | UTC creation timestamp |

#### `ImageDetails` (Inspect View — FR-020, FR-007)
| Field | Type | Description |
|---|---|---|
| `id` | `str` | Full image ID |
| `short_id` | `str` | 12-char short ID |
| `repo_tags` | `tuple[str, ...]` | Associated tags |
| `repo_digests` | `tuple[str, ...]` | Content digests |
| `size_bytes` | `int` | Image size in bytes |
| `created_at` | `datetime` | UTC creation timestamp |
| `architecture` | `str` | Target CPU architecture (e.g., `"amd64"`) |
| `os` | `str` | Target OS (e.g., `"linux"`) |
| `entrypoint` | `tuple[str, ...]` | Default entrypoint (**redacted** via `SecretRedactor`) |
| `cmd` | `tuple[str, ...]` | Default command (**redacted** via `SecretRedactor`) |
| `exposed_ports` | `tuple[str, ...]` | Exposed ports (e.g., `"5432/tcp"`) |
| `env` | `dict[str, str]` | Image default environment variables (**redacted**) |
| `labels` | `dict[str, str]` | Image labels (**redacted**) |

#### `PullImageResult` (FR-021)
| Field | Type | Description |
|---|---|---|
| `id` | `str` | Pulled image ID |
| `short_id` | `str` | 12-char short ID |
| `reference` | `str` | Caller-requested image reference |
| `normalized_reference` | `str` | Fully qualified registry reference pulled |

#### `BuildImageResult` (FR-022)
| Field | Type | Description |
|---|---|---|
| `id` | `str` | Built image ID |
| `short_id` | `str` | 12-char short ID |
| `name` | `str` | Image repository name (e.g., `"app"`) |
| `tag` | `str` | Image tag (e.g., `"v1"`) |
| `reference` | `str` | Combined `"name:tag"` (e.g., `"app:v1"`) |

---

### 2.3 Volume Entities

#### `VolumeSummary` (List View — FR-024)
| Field | Type | Description |
|---|---|---|
| `name` | `str` | Unique volume name |
| `driver` | `str` | Volume driver (e.g., `"local"`) |
| `scope` | `str` | Volume scope (e.g., `"local"`) |
| `anonymous` | `bool` | Whether anonymous |
| `created_at` | `datetime \| None` | UTC creation timestamp |

#### `VolumeDetails` (Inspect View — FR-024, FR-003, FR-007)
| Field | Type | Description |
|---|---|---|
| `name` | `str` | Unique volume name |
| `driver` | `str` | Volume driver |
| `scope` | `str` | Volume scope |
| `anonymous` | `bool` | Whether anonymous |
| `labels` | `dict[str, str]` | Redacted volume labels |
| `options` | `dict[str, str]` | Redacted driver options (host path options sanitized) |
| `created_at` | `datetime \| None` | UTC creation timestamp |

*(Note: Raw host filesystem `Mountpoint` paths under `/home/<user>/.local/share/containers/...` are intentionally omitted from `VolumeSummary` and `VolumeDetails` to satisfy FR-003: never expose internal host paths.)*

---

### 2.4 Network Entities

#### `NetworkSubnet`
| Field | Type | Description |
|---|---|---|
| `subnet` | `str` | CIDR block (e.g., `"10.89.0.0/24"`) |
| `gateway` | `str \| None` | Gateway IP if configured |

#### `NetworkSummary` (List View — FR-027)
| Field | Type | Description |
|---|---|---|
| `id` | `str` | Network ID |
| `name` | `str` | Unique network name |
| `driver` | `str` | Driver (e.g., `"bridge"`) |
| `subnets` | `tuple[NetworkSubnet, ...]` | Subnet configurations |
| `internal` | `bool` | Whether isolated from external traffic |
| `dns_enabled` | `bool` | Whether container DNS resolution is enabled |
| `created_at` | `datetime \| None` | UTC creation timestamp |

#### `NetworkDetails` (Inspect View — FR-027, FR-007)
Extends `NetworkSummary` fields with:
| Field | Type | Description |
|---|---|---|
| `labels` | `dict[str, str]` | Redacted network labels |
| `options` | `dict[str, str]` | Redacted network options |
| `ipv6_enabled` | `bool` | IPv6 enablement flag |

*(Note: Libpod v5 `GET /networks/{name}/json` does not return attached container lists directly; per-container network attachments are exposed on `ContainerDetails.networks`, and network deletion enforces referential safety against attached containers.)*

---

### 2.5 Pagination Entities (FR-008)

#### `PaginationRequest`
| Field | Type | Rules |
|---|---|---|
| `limit` | `int` | Defaults to injected `default_page_limit` (20); MUST satisfy `1 <= limit <= max_page_limit` (default max 100). Operational bounds are constructor-injected from `application/container.py` (never imported from `application.config` in `domain`). |
| `offset` | `int` | Defaults to `0`; MUST satisfy `offset >= 0` |

#### `Page[T]`
| Field | Type | Description |
|---|---|---|
| `items` | `tuple[T, ...]` | Sliced items for current page |
| `total` | `int` | Total matching items before slicing |
| `limit` | `int` | Applied page size |
| `offset` | `int` | Applied starting index |
| `returned` | `int` | `len(items)` |
| `has_more` | `bool` | `offset + returned < total` |
| `next_offset` | `int \| None` | `offset + returned` if `has_more` else `None` |

---

## 3. Entity Relationships & Referential Safety Rules

```text
Image (1) ──< instantiates ── (*) Container
Volume (*) ──< mounted by ─── (*) Container
Network (*) ──< attaches ──── (*) Container
```

Deletion safety invariants enforced across use cases:
- **Container removal**: Prohibited if `state in {RUNNING, PAUSED, RESTARTING}` (must be stopped first; no forced deletion).
- **Image removal**: Prohibited if referenced by any existing container (running or stopped) -> `ResourceInUseError`.
- **Volume removal**: Prohibited if mounted by any existing container (running or stopped) -> `ResourceInUseError`.
- **Network removal**: Prohibited if attached to any existing container (running or stopped) -> `ResourceInUseError`.

---

## 4. Container Lifecycle State Transitions

```text
[Non-Existent]
     │ create_container(start=False)
     ▼
  CREATED ──────────► remove_container(confirm=True) ──► [Deleted]
     │
     │ create_container(start=True) OR start_container OR restart_container
     ▼
  RUNNING ◄──── restart_container ────► RUNNING
     │  ▲
     │  │ start_container / restart_container
     │  │ (start_container: CREATED / STOPPED / EXITED;
     │  │  restart_container: CREATED / RUNNING / STOPPED / EXITED)
     │
     │ stop_container(confirm=True) OR natural command completion
     ▼
STOPPED / EXITED ───► remove_container(confirm=True) ──► [Deleted]
```

Explicit Invalid-State Guard Matrix:
- `start_container` -> Allowed only from `{CREATED, STOPPED, EXITED}`; when `state in {RUNNING, PAUSED, RESTARTING, DEAD}` -> `InvalidResourceStateError` ("Container cannot be started from its current state.").
- `stop_container` -> Allowed from `{RUNNING, PAUSED, RESTARTING}`; when `state in {CREATED, STOPPED, EXITED, DEAD}` -> `InvalidResourceStateError` ("Container is not running.").
- `restart_container` -> Allowed from `{CREATED, RUNNING, STOPPED, EXITED}` (transitions container to `RUNNING`).
- `remove_container` when `state in {RUNNING, PAUSED, RESTARTING}` -> `InvalidResourceStateError` ("Container is currently active; stop it before removing.").
- `exec_container_command` when `state != RUNNING` -> `InvalidResourceStateError` ("Cannot execute commands in a container that is not running.").
- `get_container_logs` -> Allowed in any existing state (`CREATED`, `RUNNING`, `PAUSED`, `RESTARTING`, `STOPPED`, `EXITED`, `DEAD`) so developers can debug crashed or short-lived containers (e.g., `echo`).

---

## 5. Domain Exception Taxonomy

Every exception inherits from `DomainError(code: str, message: str, hint: str | None = None)` in `domain/exceptions.py`:

| Exception Class | Error Code | Trigger Condition |
|---|---|---|
| `ValidationError` | `VALIDATION_ERROR` | Wildcards, invalid identifier syntax, out-of-range `limit`/`tail`/`offset`, malformed Dockerfile, empty command |
| `RemoteHostUnsupportedError` | `REMOTE_HOST_UNSUPPORTED` | Remote host URI (`ssh://`, `tcp://`, `http://`, `https://`) in configuration or parameters |
| `RootlessRequiredError` | `ROOTLESS_REQUIRED` | Root UID process, rootful socket path, socket owned by another UID, or `/libpod/info` reports `rootless=false` |
| `ConfirmationRequiredError` | `CONFIRMATION_REQUIRED` | Destructive operation (`stop_container`, `remove_*`) called without `confirm=True` |
| `ResourceNotFoundError` | `RESOURCE_NOT_FOUND` | Container, image, volume, or network does not exist |
| `ImageNotLocalError` | `IMAGE_NOT_LOCAL` | `create_container` references an image not present in local Podman storage (no auto-pull) |
| `ResourceConflictError` | `RESOURCE_CONFLICT` | Duplicate container, volume, network name, or duplicate `build_image` target tag |
| `ResourceInUseError` | `RESOURCE_IN_USE` | Attempting to remove an image, volume, or network referenced by any existing container |
| `InvalidResourceStateError` | `INVALID_STATE` | Starting a running container, stopping a stopped container, removing a running container, or exec on a non-running container |
| `BuildFailedError` | `BUILD_FAILED` | Inline Dockerfile build failed in Podman (returns redacted, host-path-sanitized build error summary) |
| `PodmanUnavailableError` | `PODMAN_UNAVAILABLE` | Local rootless Podman socket missing, refused, or unreachable |
| `OperationTimeoutError` | `OPERATION_TIMEOUT` | Podman operation exceeded configured timeout |
| `OperationCancelledError` | `OPERATION_CANCELLED` | In-flight operation cancelled by MCP client |
| `PodmanRuntimeError` | `RUNTIME_ERROR` | Unexpected sanitized Podman API error (no raw stack traces or host paths) |
