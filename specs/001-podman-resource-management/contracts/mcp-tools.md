# Contract: Podman MCP Server v0 Tool Catalog

**Feature**: `001-podman-resource-management`  
**Transport**: MCP `stdio` (JSON-RPC 2.0)  
**Contract Version**: `0.1.0`  
**Total Tools**: 22 (9 Container, 5 Image, 4 Volume, 4 Network)

All tool inputs and outputs are strictly typed Pydantic v2 schemas in English (FR-002). Every tool returns either `ToolSuccess[T]` or `ToolError` as defined in [error-model.md](./error-model.md). All identifier inputs reject wildcards (`*`, `?`), empty strings, `.`, `..`, control characters, shell metacharacters, and remote host URIs as defined in [data-model.md](../data-model.md).

---

## Common Reusable Schema Fragments

### `PaginationMetadata`
```json
{
  "total": 12,
  "limit": 20,
  "offset": 0,
  "returned": 12,
  "has_more": false,
  "next_offset": null
}
```

### `PortMappingInput`
| Field | Type | Required | Constraints / Default |
|---|---|---|---|
| `container_port` | `integer` | Yes | `1..65535` |
| `host_port` | `integer` | Yes | `1..65535` |
| `protocol` | `string` | No | Default `"tcp"`; validated in domain against `{"tcp", "udp"}` so invalid values return `ToolError(code="VALIDATION_ERROR")` |
| `host_ip` | `string` | No | Default `"127.0.0.1"` (valid IPv4/IPv6 literal parsed via `ipaddress.ip_address`) |

### `VolumeMountInput`
| Field | Type | Required | Constraints / Default |
|---|---|---|---|
| `volume_name` | `string` | Yes | Valid exact `VolumeName` (named Podman volume only; host paths rejected) |
| `target_path` | `string` | Yes | Valid absolute `ContainerPath` (starts with `/`, no `..`) |
| `read_only` | `boolean` | No | Default `false` |

---

## 1. Container Tools (FR-010 – FR-018)

### 1.1 `list_containers`
- **Description**: List local rootless Podman containers with bounded pagination.
- **Timeout Category**: `default`
- **Inputs**:
  - `all`: `boolean = true` (include stopped/exited containers; `false` returns running only)
  - `limit`: `integer | null = null` (`1 <= limit <= max_page_limit`, defaults to `default_page_limit` = 20)
  - `offset`: `integer = 0` (`>= 0`)
- **Output `data`**:
  - `containers`: `list[ContainerSummary]` (`id`, `short_id`, `name`, `image`, `state`, `status`, `ports`, `created_at`)
  - `pagination`: `PaginationMetadata`

### 1.2 `create_container`
- **Description**: Create a local rootless container from an existing local image and start it in detached background mode by default. Does not auto-pull missing images.
- **Timeout Category**: `default`
- **Inputs**:
  - `name`: `string` (required, unique validated `ContainerName`)
  - `image`: `string` (required, validated `ImageReference`; must exist locally)
  - `command`: `list[string] | null = null` (explicit non-empty executable + args array; never shell-interpolated)
  - `ports`: `list[PortMappingInput] = []`
  - `env`: `dict[str, str] = {}` (validated env keys; values without NUL bytes)
  - `volumes`: `list[VolumeMountInput] = []` (named volume mounts)
  - `network`: `string | null = null` (validated exact `NetworkName`)
  - `start`: `boolean = true` (if `true`, immediately starts container in detached rootless mode)
- **Output `data`**:
  - `id`: `string`
  - `short_id`: `string`
  - `name`: `string`
  - `image`: `string`
  - `state`: `string`
  - `started`: `boolean`
- **Specific Errors**: `IMAGE_NOT_LOCAL`, `RESOURCE_CONFLICT`, `RESOURCE_NOT_FOUND` (if specified network does not exist), `VALIDATION_ERROR`, `REMOTE_HOST_UNSUPPORTED`, `PODMAN_UNAVAILABLE`.

### 1.3 `inspect_container`
- **Description**: Inspect detailed metadata for a local container by exact name or ID, with sensitive values redacted.
- **Timeout Category**: `default`
- **Inputs**:
  - `container`: `string` (required, exact `ContainerIdOrName`)
- **Output `data`**: `ContainerDetails` (all `env`, `labels`, and `command` redacted; no raw host paths).
- **Specific Errors**: `RESOURCE_NOT_FOUND`, `VALIDATION_ERROR`.

### 1.4 `start_container`
- **Description**: Start a created or stopped local container by exact name or ID.
- **Timeout Category**: `default`
- **Inputs**:
  - `container`: `string` (required, exact `ContainerIdOrName`)
- **Output `data`**: `{ "id": str, "name": str, "state": "running" }`
- **Specific Errors**: `RESOURCE_NOT_FOUND`, `INVALID_STATE` (already running).

### 1.5 `stop_container` *(Destructive — Confirmation Required)*
- **Description**: Stop a running local container by exact name or ID. Requires explicit `confirm=true`.
- **Timeout Category**: `default` (per-request HTTP timeout automatically extended to `max(default_timeout, timeout_seconds + 5s)` when `timeout_seconds` is set)
- **Inputs**:
  - `container`: `string` (required, exact `ContainerIdOrName`)
  - `confirm`: `boolean = false` (**MUST be `true`** per FR-006; omitted or `false` returns `CONFIRMATION_REQUIRED`)
  - `timeout_seconds`: `integer | null = null` (optional graceful stop wait before kill, `1..60`, default `10`)
- **Output `data`**: `{ "id": str, "name": str, "state": "stopped" }`
- **Specific Errors**: `CONFIRMATION_REQUIRED`, `VALIDATION_ERROR`, `RESOURCE_NOT_FOUND`, `INVALID_STATE` (not running).

### 1.6 `restart_container`
- **Description**: Restart a local container by exact name or ID.
- **Timeout Category**: `default` (per-request HTTP timeout automatically extended to `max(default_timeout, timeout_seconds + 5s)` when `timeout_seconds` is set)
- **Inputs**:
  - `container`: `string` (required, exact `ContainerIdOrName`)
  - `timeout_seconds`: `integer | null = null` (optional graceful stop wait, `1..60`, default `10`)
- **Output `data`**: `{ "id": str, "name": str, "state": "running" }`
- **Specific Errors**: `VALIDATION_ERROR`, `RESOURCE_NOT_FOUND`.

### 1.7 `remove_container` *(Destructive — Confirmation Required)*
- **Description**: Remove a stopped or created local container by exact name or ID. Never forces deletion of a running container. Requires explicit `confirm=true`.
- **Timeout Category**: `default`
- **Inputs**:
  - `container`: `string` (required, exact `ContainerIdOrName`)
  - `confirm`: `boolean = false` (**MUST be `true`** per FR-006)
- **Output `data`**: `{ "id": str, "name": str, "removed": true }`
- **Specific Errors**: `CONFIRMATION_REQUIRED`, `RESOURCE_NOT_FOUND`, `INVALID_STATE` (container is currently active: running, paused, or restarting).

### 1.8 `get_container_logs`
- **Description**: Retrieve recent redacted logs from a local container by exact name or ID, bounded by line count and byte cap.
- **Timeout Category**: `default`
- **Inputs**:
  - `container`: `string` (required, exact `ContainerIdOrName`)
  - `tail`: `integer = 100` (`1 <= tail <= max_log_lines`, default max `1000`; `<= 0` or `> max_log_lines` returns `VALIDATION_ERROR` specifying allowed range)
  - `stdout`: `boolean = true`
  - `stderr`: `boolean = true` (at least one of `stdout`/`stderr` must be `true`)
  - `timestamps`: `boolean = false`
- **Output `data`**:
  - `container`: `string`
  - `lines`: `list[string]` (redacted)
  - `returned_lines`: `integer`
  - `returned_bytes`: `integer`
  - `truncated`: `boolean`
  - `truncation_reason`: `string | null`
- **Specific Errors**: `VALIDATION_ERROR`, `RESOURCE_NOT_FOUND`.

### 1.9 `exec_container_command`
- **Description**: Execute a non-interactive command inside a running local container using an explicit executable and argument list (no shell interpolation), returning exit status and bounded, redacted output.
- **Timeout Category**: `exec` (default `30s`; overridden per call when `timeout_seconds` is provided, up to `max_exec_timeout_seconds`)
- **Inputs**:
  - `container`: `string` (required, exact `ContainerIdOrName`)
  - `command`: `list[string]` (required, non-empty explicit argv array `1..128` elements)
  - `env`: `dict[str, str] = {}` (validated env keys)
  - `workdir`: `string | null = null` (validated absolute `ContainerPath`)
  - `timeout_seconds`: `integer | null = null` (`1..max_exec_timeout_seconds`, configured via `PODMAN_MAX_EXEC_TIMEOUT_SECONDS`, default `120`)
- **Output `data`**:
  - `container`: `string`
  - `command`: `list[string]`
  - `exit_code`: `integer`
  - `stdout`: `string` (redacted, byte-capped)
  - `stderr`: `string` (redacted, byte-capped)
  - `truncated`: `boolean`
- **Specific Errors**: `VALIDATION_ERROR`, `RESOURCE_NOT_FOUND`, `INVALID_STATE` (container not running), `OPERATION_TIMEOUT`, `OPERATION_CANCELLED`.

---

## 2. Image Tools (FR-019 – FR-023)

### 2.1 `list_images`
- **Description**: List local Podman images with bounded pagination.
- **Timeout Category**: `default`
- **Inputs**:
  - `limit`: `integer | null = null` (`1..max_page_limit`, default `20`)
  - `offset`: `integer = 0` (`>= 0`)
- **Output `data`**:
  - `images`: `list[ImageSummary]` (`id`, `short_id`, `repo_tags`, `size_bytes`, `created_at`)
  - `pagination`: `PaginationMetadata`

### 2.2 `inspect_image`
- **Description**: Inspect detailed metadata for a local image by exact reference or ID, with sensitive fields redacted.
- **Timeout Category**: `default`
- **Inputs**:
  - `image`: `string` (required, exact `ImageIdOrReference`)
- **Output `data`**: `ImageDetails` (redacted `env`, `labels`, `entrypoint`, and `cmd`).
- **Specific Errors**: `RESOURCE_NOT_FOUND`, `VALIDATION_ERROR`.

### 2.3 `pull_image` *(Long-Running — Emits MCP Progress)*
- **Description**: Pull an image from Docker Hub (default for unqualified references) or another public OCI registry by exact image reference. Emits progress notifications when supported by the client.
- **Timeout Category**: `pull` (default `300s`)
- **Inputs**:
  - `reference`: `string` (required, exact `ImageReference`, e.g., `"postgres:15"`, `"bitnami/postgresql:15.4"`, `"ghcr.io/org/app:v1.0"`)
- **Output `data`**:
  - `id`: `string`
  - `short_id`: `string`
  - `reference`: `string`
  - `normalized_reference`: `string`
- **Specific Errors**: `VALIDATION_ERROR`, `REMOTE_HOST_UNSUPPORTED`, `RESOURCE_NOT_FOUND` (remote image/tag not found), `OPERATION_TIMEOUT`, `OPERATION_CANCELLED`, `PODMAN_UNAVAILABLE`.

### 2.4 `build_image` *(Long-Running — Emits MCP Progress)*
- **Description**: Build a local image from inline Dockerfile content using an isolated in-memory ephemeral build context (no host filesystem access) and a unique target `name:tag`. Emits progress notifications when supported by the client.
- **Timeout Category**: `build` (default `300s`)
- **Inputs**:
  - `tag`: `string` (required, unique validated `ImageBuildTag`, e.g., `"app:v1"`)
  - `dockerfile`: `string` (required, non-empty inline Dockerfile text, max `max_dockerfile_bytes`, must include a `FROM` instruction)
  - `no_cache`: `boolean = false`
- **Output `data`**:
  - `id`: `string`
  - `short_id`: `string`
  - `name`: `string`
  - `tag`: `string`
  - `reference`: `string`
- **Specific Errors**: `VALIDATION_ERROR`, `RESOURCE_CONFLICT` (target `name:tag` already exists locally), `BUILD_FAILED` (invalid Dockerfile or build step error, sanitized), `OPERATION_TIMEOUT`, `OPERATION_CANCELLED`.

### 2.5 `remove_image` *(Destructive — Confirmation Required)*
- **Description**: Remove an unused local image by exact reference or ID. Refuses deletion if referenced by any container. Requires explicit `confirm=true`.
- **Timeout Category**: `default`
- **Inputs**:
  - `image`: `string` (required, exact `ImageIdOrReference`)
  - `confirm`: `boolean = false` (**MUST be `true`** per FR-006)
- **Output `data`**: `{ "image": str, "removed": true }`
- **Specific Errors**: `CONFIRMATION_REQUIRED`, `RESOURCE_NOT_FOUND`, `RESOURCE_IN_USE`.

---

## 3. Volume Tools (FR-024 – FR-026)

### 3.1 `list_volumes`
- **Description**: List local Podman volumes with bounded pagination.
- **Timeout Category**: `default`
- **Inputs**:
  - `limit`: `integer | null = null` (`1..max_page_limit`, default `20`)
  - `offset`: `integer = 0` (`>= 0`)
- **Output `data`**:
  - `volumes`: `list[VolumeSummary]` (`name`, `driver`, `scope`, `anonymous`, `created_at`)
  - `pagination`: `PaginationMetadata`

### 3.2 `inspect_volume`
- **Description**: Inspect metadata for a local volume by exact name (redacted, without exposing raw host filesystem paths).
- **Timeout Category**: `default`
- **Inputs**:
  - `name`: `string` (required, exact `VolumeName`)
- **Output `data`**: `VolumeDetails`
- **Specific Errors**: `RESOURCE_NOT_FOUND`, `VALIDATION_ERROR`.

### 3.3 `create_volume`
- **Description**: Create a new local named Podman volume. Fails if the name already exists.
- **Timeout Category**: `default`
- **Inputs**:
  - `name`: `string` (required, unique exact `VolumeName`)
  - `labels`: `dict[str, str] = {}` (validated `LabelMap`)
- **Output `data`**: `{ "name": str, "driver": str, "created_at": str | null }`
- **Specific Errors**: `VALIDATION_ERROR`, `RESOURCE_CONFLICT`.

### 3.4 `remove_volume` *(Destructive — Confirmation Required)*
- **Description**: Remove an unused local volume by exact name. Refuses deletion if mounted by any container. Requires explicit `confirm=true`.
- **Timeout Category**: `default`
- **Inputs**:
  - `name`: `string` (required, exact `VolumeName`)
  - `confirm`: `boolean = false` (**MUST be `true`** per FR-006)
- **Output `data`**: `{ "name": str, "removed": true }`
- **Specific Errors**: `CONFIRMATION_REQUIRED`, `RESOURCE_NOT_FOUND`, `RESOURCE_IN_USE`.

---

## 4. Network Tools (FR-027 – FR-029)

### 4.1 `list_networks`
- **Description**: List local Podman networks with bounded pagination.
- **Timeout Category**: `default`
- **Inputs**:
  - `limit`: `integer | null = null` (`1..max_page_limit`, default `20`)
  - `offset`: `integer = 0` (`>= 0`)
- **Output `data`**:
  - `networks`: `list[NetworkSummary]` (`id`, `name`, `driver`, `subnets`, `internal`, `dns_enabled`, `created_at`)
  - `pagination`: `PaginationMetadata`

### 4.2 `inspect_network`
- **Description**: Inspect detailed metadata for a local network by exact name or ID.
- **Timeout Category**: `default`
- **Inputs**:
  - `network`: `string` (required, exact `NetworkIdOrName`)
- **Output `data`**: `NetworkDetails`
- **Specific Errors**: `RESOURCE_NOT_FOUND`, `VALIDATION_ERROR`.

### 4.3 `create_network`
- **Description**: Create a new local Podman network. Fails if the name already exists.
- **Timeout Category**: `default`
- **Inputs**:
  - `name`: `string` (required, unique exact `NetworkName`)
  - `internal`: `boolean = false`
  - `labels`: `dict[str, str] = {}` (validated `LabelMap`)
- **Output `data`**: `{ "id": str, "name": str, "driver": str, "internal": bool }`
- **Specific Errors**: `VALIDATION_ERROR`, `RESOURCE_CONFLICT`.

### 4.4 `remove_network` *(Destructive — Confirmation Required)*
- **Description**: Remove an unused local network by exact name or ID. Refuses deletion if attached to any container. Requires explicit `confirm=true`.
- **Timeout Category**: `default`
- **Inputs**:
  - `network`: `string` (required, exact `NetworkIdOrName`)
  - `confirm`: `boolean = false` (**MUST be `true`** per FR-006)
- **Output `data`**: `{ "network": str, "removed": true }`
- **Specific Errors**: `CONFIRMATION_REQUIRED`, `RESOURCE_NOT_FOUND`, `RESOURCE_IN_USE`.
