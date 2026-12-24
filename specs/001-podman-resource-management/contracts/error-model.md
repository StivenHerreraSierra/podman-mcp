# Contract: Standardized MCP Response & Error Model

**Feature**: `001-podman-resource-management`  
**Contract Version**: `0.1.0`  
**Language**: English-only (FR-002, Constitution Principle IX)

## 1. Response Envelope Structure

Every MCP tool exposed by the Podman MCP Server returns a strongly-typed JSON object adhering to one of two discriminated Pydantic v2 models keyed by the boolean `ok` field. Unhandled exceptions NEVER escape across the MCP tool boundary (FR-003, SC-002).

To guarantee that invalid argument ranges and allowlist violations always return the `ToolError` envelope rather than raw pre-handler `FastMCP`/Pydantic rejections, MCP tool input schemas expose clean typed JSON Schema shapes (`str`, `int`, `bool`, `list[str]`, `PortMappingInput`, `VolumeMountInput`) while deferring range, allowlist, and semantic validation into the `error_handler`-wrapped tool body (which also converts any `pydantic.ValidationError` into a sanitized `ToolError(code="VALIDATION_ERROR")`).

### 1.1 Success Envelope (`ToolSuccess[T]`)

```json
{
  "ok": true,
  "message": "Container 'app' created and started in detached rootless mode.",
  "data": { ... }
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `ok` | `literal true` | Yes | Discriminator indicating successful execution. |
| `message` | `string` | Yes | Concise, human-readable English confirmation message. |
| `data` | `T` (tool-specific typed object) | Yes | Strongly-typed payload containing resource details, pagination metadata, or execution output. |

### 1.2 Error Envelope (`ToolError`)

```json
{
  "ok": false,
  "error": {
    "code": "IMAGE_NOT_LOCAL",
    "message": "Image 'postgres:15' does not exist in local Podman storage.",
    "hint": "Pull the image first using pull_image or build it using build_image before creating the container.",
    "retryable": false
  }
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `ok` | `literal false` | Yes | Discriminator indicating failure. |
| `error.code` | `ErrorCode` (enum string) | Yes | Stable machine-readable error code for agent decision-making. |
| `error.message` | `string` | Yes | Clear English explanation sanitized of secrets, stack traces, and host file paths. |
| `error.hint` | `string \| null` | No | Actionable remediation guidance for the calling AI agent or developer. |
| `error.retryable` | `boolean` | Yes | Indicates whether retrying the operation later may succeed (e.g., timeout or transient unavailability). |

## 2. Canonical Error Code Registry

| Error Code | Retryable | Trigger & Agent Remediation Hint |
|---|---|---|
| `VALIDATION_ERROR` | `false` | Invalid input syntax, wildcard (`*`, `?`), empty string, `..` traversal, shell metacharacter, out-of-range `limit`/`tail`/`offset`, or malformed Dockerfile. Hint instructs caller on exact valid format/range. |
| `REMOTE_HOST_UNSUPPORTED` | `false` | Remote host target (`ssh://`, `tcp://`, `http://`, `https://`, or remote host config) detected. Hint states only local rootless Podman operations are supported. |
| `ROOTLESS_REQUIRED` | `false` | Rootful Podman daemon/socket detected or server launched as UID 0. Hint instructs connecting to the local rootless user Podman socket. |
| `CONFIRMATION_REQUIRED` | `false` | Destructive tool (`stop_container`, `remove_container`, `remove_image`, `remove_volume`, `remove_network`) invoked without `confirm=true`. Hint instructs retrying with `confirm: true` after verifying the exact target identifier. |
| `RESOURCE_NOT_FOUND` | `false` | Target container, image, volume, or network does not exist locally. Hint suggests listing existing resources to verify the exact name or ID. |
| `IMAGE_NOT_LOCAL` | `false` | `create_container` requested an image not stored locally. Hint instructs calling `pull_image` or `build_image` first. |
| `RESOURCE_CONFLICT` | `false` | Target container, volume, network name, or `build_image` tag already exists locally. Hint suggests choosing a unique name/tag or removing the existing resource first. |
| `RESOURCE_IN_USE` | `false` | Attempting to remove an image, volume, or network still referenced by an existing container. Hint instructs stopping and removing dependent containers first. |
| `INVALID_STATE` | `false` | Invalid lifecycle transition (starting a running container, stopping an already stopped container, removing a running container, or executing a command inside a non-running container). Hint states required state transition. |
| `BUILD_FAILED` | `false` | Inline Dockerfile build failed in Podman. Message includes redacted, host-path-sanitized build failure detail capped at 4 KiB (tail) to protect context windows. |
| `PODMAN_UNAVAILABLE` | `true` | Local rootless Podman socket is not running, missing, or unreachable. Hint suggests verifying `systemctl --user status podman.socket` / starting the rootless Podman service. |
| `OPERATION_TIMEOUT` | `true` | Podman operation exceeded its configured timeout. Hint suggests retrying or increasing the operation timeout configuration. |
| `OPERATION_CANCELLED` | `false` | Operation was cancelled by the MCP client prior to completion. |
| `RUNTIME_ERROR` | `true` | Unexpected Podman API or internal failure. Never exposes Python tracebacks, local filesystem paths, or credentials. |

## 3. Security & Sanitization Guarantees

1. **Zero Stack Traces**: Python tracebacks, module paths, and line numbers are logged internally to `stderr` only and never returned in `ToolError`.
2. **Zero Host Path Leakage**: Host paths matching `/home/...`, `/root/...`, `/run/user/...`, `/var/...`, `/tmp/...` are scrubbed from error messages and inspection payloads before returning to the MCP client (FR-003).
3. **Mandatory Secret Redaction**: Any credential-like environment variables, labels, auth headers, URL passwords, tokens, JWTs, or private keys in inspection metadata, logs, exec output, or build error summaries are replaced with `[REDACTED]` (FR-007).
4. **Protocol Framing Hygiene**: All structured server logs go strictly to `stderr`; `stdout` carries exclusively MCP JSON-RPC messages (Constitution Principle VII).
