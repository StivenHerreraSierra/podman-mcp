# Feature Specification: Podman MCP Server v0 — Local Resource Management

**Feature Branch**: `001-podman-resource-management`

**Created**: 2026-12-23

**Status**: Draft

**Input**: User description: "Podman MCP Server v0 exposing tools for AI agents to create, inspect, list, operate, and remove local rootless Podman containers, images, volumes, and networks (including inline Dockerfile image builds, registry image pulls, container lifecycle start/stop/restart, non-interactive command execution, and bounded log retrieval) with stable typed contracts and strict safety guardrails."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Manage Local Container Lifecycle (Priority: P1)

As a software developer interacting with an AI agent, I want to list, create-and-start, inspect, start, stop, restart, and remove local containers in rootless background mode so I can spin up and manage development dependencies (such as local databases or services) without manually administering container runtimes.

**Why this priority**: Container creation, visibility, lifecycle control, and cleanup represent the core day-to-day workflow of local development environments and immediately deliver standalone value as an MVP.

**Independent Test**: Can be fully tested by listing containers, creating and starting a detached container from an existing local image with optional configuration, inspecting its redacted details, stopping/restarting it, and removing it with explicit confirmation—verifying structured success and error responses at every step.

**Acceptance Scenarios**:

1. **Given** the local rootless Podman service is running, **When** the user requests a list of containers (optionally specifying pagination and limit parameters), **Then** the system returns a bounded list containing each container's identifier, name, port mappings, and current state, along with pagination metadata.
2. **Given** an image `"postgres:15"` exists locally and no container named `"app"` exists, **When** the user requests creating a container named `"app"` with image `"postgres:15"` (optionally specifying command/arguments, port mappings, environment variables, volume mounts, or a network), **Then** the system creates and starts the container in rootless, detached (background) mode by default and returns a success response containing the new container identifier and name.
3. **Given** a suitable base image exists locally and no container named `"app"` exists, **When** the user requests creating a container named `"app"` with that image and explicit command arguments such as `["echo", "Hello, world!"]`, **Then** the system creates and starts the container in rootless, detached mode and returns a success response containing the container identifier.
4. **Given** the image `"postgres:15"` does not exist locally, **When** the user requests creating a container using `"postgres:15"`, **Then** the system does not automatically download the image and returns a structured error indicating that the specified image does not exist locally.
5. **Given** a container named `"app"` already exists, **When** the user requests creating another container named `"app"`, **Then** the system rejects the request with a structured error indicating that the container name already exists.
6. **Given** a container named `"app"` exists, **When** the user requests inspecting `"app"`, **Then** the system returns structured container details consistent with standard Podman inspection metadata, with sensitive fields (such as passwords, tokens, API keys, and secret environment variables) redacted.
7. **Given** a running container named `"app"`, **When** the user requests stopping it with explicit confirmation, **Then** the system stops the container and returns a structured success confirmation; **When** the user requests starting or restarting it, **Then** the system transitions the container to the requested running state and returns a structured success confirmation.
8. **Given** a stopped container named `"app"`, **When** the user requests removing `"app"` with explicit confirmation, **Then** the system removes the container and returns a structured success confirmation.
9. **Given** no container named `"app"` exists, **When** the user requests inspecting, starting, stopping, restarting, or removing `"app"`, **Then** the system returns a structured error indicating that the container does not exist.

---

### User Story 2 - Inspect Logs and Run Commands in Running Containers (Priority: P2)

As a software developer troubleshooting a local environment through an AI agent, I want to retrieve recent container logs and execute non-interactive diagnostic commands inside running containers so I can diagnose startup failures, run migrations, or verify service health without leaving the conversation.

**Why this priority**: Once containers are running, reading logs and executing one-off commands are the primary ways developers verify and debug their local environments.

**Independent Test**: Can be fully tested against a running container by fetching default logs (100 lines), fetching custom bounded line counts, verifying secret redaction in log output, and running both valid and failing non-interactive commands with bounded output and timeouts.

**Acceptance Scenarios**:

1. **Given** a container named `"app"` exists with log output, **When** the user requests its logs without specifying a line count, **Then** the system returns up to the most recent 100 lines (subject to an enforced maximum byte cap) with sensitive values redacted.
2. **Given** a container named `"app"` exists, **When** the user requests its logs with an invalid or out-of-range line count (zero, negative, or exceeding the configured maximum line limit), **Then** the system rejects the request with a clear validation error specifying the allowed range; when a valid line count exceeds the configured byte cap, **Then** the system returns the output truncated to the byte cap with a truncation indicator.
3. **Given** a running container named `"app"`, **When** the user requests executing a non-interactive command passed as an explicit executable and argument list (without shell interpolation), **Then** the system executes the command inside `"app"` within the configured timeout and returns the exit status along with bounded, redacted output.
4. **Given** a stopped or non-existent container `"app"`, **When** the user requests executing a command inside `"app"`, **Then** the system returns a structured error explaining that the container is not running or does not exist.

---

### User Story 3 - Manage Local Images (List, Pull, Build Inline, Inspect, Remove) (Priority: P2)

As a software developer using an AI agent, I want to list, inspect, pull images from Docker Hub or other public OCI registries, build custom images from inline Dockerfile content, and remove unused images so I can prepare the exact container images required for local testing.

**Why this priority**: Containers depend on local images (and container creation intentionally does not auto-pull missing images), making image acquisition and inline builds essential to complete end-to-end local environment setup.

**Independent Test**: Can be fully tested by pulling a public image, building an image from valid inline Dockerfile content, failing cleanly on an invalid Dockerfile, listing/inspecting images, verifying that removing an in-use image is blocked, and removing an unused image with explicit confirmation.

**Acceptance Scenarios**:

1. **Given** the local Podman service is running, **When** the user requests a list of local images, **Then** the system returns a bounded, paginated list of images with identifiers, repository/tag names, sizes, and creation timestamps.
2. **Given** network access to a public OCI registry, **When** the user requests pulling a valid image reference (defaulting to Docker Hub when no registry host is specified, such as `"postgres:15"` or `"bitnami/postgresql:15.4"`, or an explicit public registry such as `"ghcr.io/org/app:v1.0"`), **Then** the system downloads the image, emits progress updates when supported by the client, and returns a structured success response with the image reference and identifier.
3. **Given** valid inline Dockerfile content and a unique target image reference `"app:v1"`, **When** the user requests building the image, **Then** the system builds `"app:v1"` using an isolated ephemeral build context containing only the inline Dockerfile and returns a structured success response including the image name, tag, and identifier.
4. **Given** invalid or malformed inline Dockerfile content, **When** the user requests building an image, **Then** the system returns a structured, actionable error indicating that the Dockerfile is invalid or the build failed, without exposing internal host paths or raw stack traces.
5. **Given** an image `"postgres:15"` exists locally, **When** the user requests inspecting `"postgres:15"`, **Then** the system returns structured image metadata consistent with Podman inspection details, with any sensitive fields redacted.
6. **Given** a container `"app"` currently references image `"postgres:15"`, **When** the user requests removing `"postgres:15"`, **Then** the system blocks the deletion and returns a structured error indicating that the image is currently in use by a container.
7. **Given** an image `"app:v1"` exists and is not used by any container, **When** the user requests removing `"app:v1"` with explicit confirmation, **Then** the system removes the image and returns a structured success confirmation.

---

### User Story 4 - Manage Local Volumes and Networks (Priority: P3)

As a software developer building multi-container local stacks through an AI agent, I want to list, inspect, create, and remove local Podman volumes and networks so my containers can persist data across restarts and communicate cleanly in isolated networks.

**Why this priority**: Persistent storage and isolated container networking are needed for realistic multi-service setups (such as application + database stacks) once basic container and image operations are in place.

**Independent Test**: Can be fully tested by creating a uniquely named volume and network, listing and inspecting both, attaching them to a container to verify in-use deletion protection, and removing both after the container is removed.

**Acceptance Scenarios**:

1. **Given** no volume named `"pg_data"` exists, **When** the user requests creating a volume named `"pg_data"`, **Then** the system creates the volume and returns a structured success response with the volume name.
2. **Given** no network named `"dev-net"` exists, **When** the user requests creating a network named `"dev-net"`, **Then** the system creates the network and returns a structured success response with the network name and identifier.
3. **Given** volumes and networks exist locally, **When** the user requests listing or inspecting a specific volume or network, **Then** the system returns bounded, paginated list entries or detailed inspection metadata respectively.
4. **Given** a volume `"pg_data"` or network `"dev-net"` is currently used by a container, **When** the user requests removing that volume or network, **Then** the system refuses the deletion and returns a structured error indicating the resource is in use.
5. **Given** a volume `"pg_data"` or network `"dev-net"` is not in use, **When** the user requests removing it with explicit confirmation, **Then** the system deletes the resource and returns a structured success confirmation.
6. **Given** a volume or network name already exists, **When** the user requests creating another resource with the same name, **Then** the system returns a structured error indicating the resource name already exists.

---

### User Story 5 - Enforce Stable Contracts and Safety Guardrails for AI Agents (Priority: P3)

As an AI agent developer integrating with the Podman MCP server, I want every exposed tool to have strongly-typed English contracts, strict input validation, mandatory confirmation on destructive actions, structured actionable error models, and bounded outputs so I can reliably automate and test agent workflows without depending on container CLI output parsing.

**Why this priority**: Stable contracts and defensive guardrails prevent destructive mistakes, protect agent context windows, and enable deterministic automated testing across every resource type.

**Independent Test**: Can be fully tested by invoking tools with invalid inputs (wildcards, empty strings, path traversal, shell metacharacters, remote host targets, missing confirmation flags, or unavailable Podman service) and verifying consistent, strongly-typed English error responses across all resource tools.

**Acceptance Scenarios**:

1. **Given** the local Podman service is stopped or unreachable, **When** any tool is invoked, **Then** the system returns a structured error clearly indicating that Podman is not running or unreachable, without exposing internal stack traces or host paths.
2. **Given** the user attempts to remove a volume using a wildcard name such as `"data*"`, or attempts any action using `*`, `?`, empty strings `""`, standalone `.`, path traversal `..`, control characters, or shell metacharacters, **Then** the system rejects the request with a structured validation error stating that wildcards or disallowed characters are prohibited and an exact resource identifier is required.
3. **Given** the user attempts an operation targeting a remote host, **When** the request is validated, **Then** the system rejects it with a structured error stating that only local Podman operations are supported.
4. **Given** the user requests a destructive operation (removing a container, image, volume, or network, or stopping a container) without setting the explicit confirmation parameter to true, **Then** the system refuses to execute the operation and returns a structured error requesting explicit confirmation.
5. **Given** a concurrent slow operation (such as an image pull or build) is in progress, **When** the agent invokes a fast read operation (such as listing containers), **Then** the fast operation completes independently without being blocked by the slow operation.

---

### Edge Cases

- **Podman service unavailable**: If the local rootless Podman service is not running or cannot be reached, every tool returns a structured, actionable error indicating that Podman is not running or unreachable.
- **Duplicate resource names**: Attempting to create a container, volume, or network (or build an image with a tag) using a name that already exists returns a structured conflict error stating the resource name already exists.
- **Missing resource**: Attempting to inspect, start, stop, restart, retrieve logs from, execute commands in, or remove a resource that does not exist returns a structured not-found error.
- **Wildcard and malformed identifiers**: Any identifier containing wildcards (`*`, `?`), empty strings `""`, path traversal (`..`), control characters, or shell metacharacters is rejected before reaching the Podman runtime, returning a clear validation error requiring an exact valid identifier.
- **Deleting a running container**: Attempting to remove a container that is still running returns a structured error instructing the user to stop the container first (no silent forced deletion).
- **Deleting in-use resources**: Attempting to remove an image, volume, or network referenced by any existing container (running or stopped) returns a structured conflict error stating the resource is in use.
- **Invalid lifecycle state transitions**: Requesting `start` on an already running container, `stop` on an already stopped container, or `exec` on a stopped container returns a clear, structured state error rather than failing silently or crashing.
- **Missing confirmation on destructive operations**: Calling `stop` or `remove` on any resource without explicit confirmation (`confirm: true`) is rejected before mutating state.
- **Operation timeout or client cancellation**: Long-running operations (`pull`, `build`, `exec`) that exceed their configured timeout or are cancelled by the client terminate cleanly and return a structured timeout/cancellation error.
- **Oversized collections, logs, or command output**: Collections exceeding page limits return bounded slices with pagination metadata; logs and command execution outputs exceeding configured line or byte caps are cleanly truncated with an indicator that truncation occurred.
- **Sensitive data in container configuration or logs**: Environment variables, labels, or log patterns containing credentials (e.g., passwords, tokens, API keys, secrets) are redacted before returning results to the caller.
- **Malformed inline Dockerfile or missing build instructions**: Empty inline Dockerfile content or syntactically invalid instructions fail validation or build with an actionable error message without leaving unmanaged host files behind.

## Requirements *(mandatory)*

### Functional Requirements

#### General Runtime, Security & Contract Guarantees

- **FR-001**: The system MUST operate exclusively against the local Podman service in **rootless** mode; connections to remote hosts or rootful/privileged modes MUST be rejected with a clear error.
- **FR-002**: All tool names, parameter schemas, output schemas, descriptions, and user-facing success or error messages MUST be written in clear, concise **English** and adhere to strongly-typed contracts.
- **FR-003**: Every tool invocation MUST return a structured response clearly communicating either the operation's success (with relevant resource identifiers and details) or a structured, actionable error without exposing raw stack traces, internal file paths, or sensitive host details.
- **FR-004**: If the local Podman service is not running or unreachable, every tool MUST return a structured error indicating that Podman is not running or unreachable.
- **FR-005**: The system MUST validate all input parameters using type-specific rules appropriate for their parameter kind:
  - Container, volume, and network names MUST only contain allowed Podman identifier characters (alphanumeric, `-`, `_`, and `.` where permitted by Podman, starting with an alphanumeric character).
  - Image references MUST conform to valid OCI image reference syntax (allowing registry/namespace separators `/` and version/host separators `.` and `:`).
  - Across all identifier, path, and key parameters (container/image/volume/network identifiers, container paths, and env/label keys), wildcards (`*`, `?`), empty strings `""`, standalone `.`, path traversal sequences (`..`), control characters, and shell metacharacters MUST be rejected with an error instructing the caller to provide an exact valid identifier.
  - Across structured payload parameters (`command` argv elements, `env` values, and inline `dockerfile` text), values MUST be passed strictly as typed Podman API payloads (never shell-interpolated on the host) and MUST reject NUL bytes (`\x00`), oversized payloads, and structurally invalid values (such as empty `command` arrays or inline Dockerfiles missing a `FROM` instruction).
- **FR-006**: All destructive operations—specifically removing containers, images, volumes, or networks, and stopping containers—MUST require both an exact target identifier and an explicit boolean confirmation parameter set to `true`.
- **FR-007**: The system MUST redact sensitive data (such as passwords, API keys, tokens, secrets, and sensitive environment variable values) before returning container/image inspection metadata, logs, or command outputs.
- **FR-008**: All list operations (containers, images, volumes, networks) MUST support pagination and a `limit` parameter with conservative defaults and enforced upper bounds to protect the consuming agent's context window.
- **FR-009**: Independent tool invocations MUST execute concurrently without blocking one another, enforce configurable timeouts on every Podman operation, support cooperative client cancellation, and emit progress notifications during long-running operations (image pulls and builds) when supported by the client.

#### Container Management

- **FR-010**: The system MUST allow listing local containers, returning for each item at minimum its ID, name, port mappings, and current state, with pagination and bounded limits.
- **FR-011**: The system MUST allow creating a container with a mandatory unique `name` and a mandatory locally-available `image`, plus optional `command`/`args` (as an explicit argument array), `ports`, `env`, `volumes`, and `network` attachments.
- **FR-012**: Creating a container MUST start it automatically in **detached (background)** and **rootless** mode by default (with an optional parameter to create without immediately starting), returning the created container ID and name upon success. If container creation succeeds when auto-start is enabled but the subsequent start fails, the system MUST perform best-effort cleanup removal of the unstarted container before returning the structured start error (reporting in the error hint if cleanup could not remove the container).
- **FR-013**: Creating a container MUST fail with a structured error if the target container `name` already exists or if the specified `image` does not exist locally (no automatic image pull on container creation).
- **FR-014**: The system MUST allow inspecting a container by exact name or ID, returning structured details consistent with Podman inspection metadata (subject to FR-007 secret redaction).
- **FR-015**: The system MUST allow managing container lifecycle states via explicit `start`, `stop` (requiring explicit confirmation per FR-006), and `restart` operations by exact container name or ID.
- **FR-016**: The system MUST allow removing a stopped container by exact name or ID when explicitly confirmed (FR-006), and MUST return a structured error if the container does not exist or is still running.
- **FR-017**: The system MUST allow executing non-interactive commands inside a running container by exact container name or ID, accepting an explicit command/arguments array (without shell command string interpretation), and returning the exit code plus bounded, redacted output within a configured timeout.
- **FR-018**: The system MUST allow retrieving container logs by exact container name or ID, defaulting to the most recent **100 lines**, allowing a caller-specified line count up to an enforced upper bound, and enforcing a maximum byte cap with clear truncation indication and secret redaction.

#### Image Management

- **FR-019**: The system MUST allow listing local images (returning ID, repository/tags, size, and creation timestamp) with pagination and bounded limits.
- **FR-020**: The system MUST allow inspecting a local image by exact reference or ID, returning structured metadata consistent with Podman inspection details (subject to FR-007 secret redaction).
- **FR-021**: The system MUST allow pulling images from Docker Hub (default registry when unqualified) and other public OCI registries by exact valid image reference, respecting configured timeouts and emitting progress updates when supported by the client.
- **FR-022**: The system MUST allow building a local image from **inline Dockerfile content** and a unique target image `name:tag` reference using an isolated ephemeral context containing only the inline Dockerfile, returning the built image name, tag, and ID on success, a structured conflict error if the target `name:tag` already exists, or an actionable error if the Dockerfile is invalid or the build fails.
- **FR-023**: The system MUST allow removing a local image by exact reference or ID when explicitly confirmed (FR-006), and MUST refuse deletion with a structured error if the image is currently in use by any container or does not exist.

#### Volume Management

- **FR-024**: The system MUST allow listing local volumes with pagination and bounded limits, and inspecting a volume by exact name.
- **FR-025**: The system MUST allow creating a local volume with a mandatory unique validated name, returning an error if a volume with that name already exists.
- **FR-026**: The system MUST allow removing a local volume by exact name when explicitly confirmed (FR-006), and MUST refuse deletion with a structured error if the volume is currently in use by any container or does not exist.

#### Network Management

- **FR-027**: The system MUST allow listing local networks with pagination and bounded limits, and inspecting a network by exact name or ID.
- **FR-028**: The system MUST allow creating a local network with a mandatory unique validated name, returning an error if a network with that name already exists.
- **FR-029**: The system MUST allow removing a local network by exact name or ID when explicitly confirmed (FR-006), and MUST refuse deletion with a structured error if the network is currently in use by any container or does not exist.

### Key Entities

- **Container**: A local rootless workload instance managed in detached mode. Key attributes: unique ID, unique name, source image reference, current lifecycle state (e.g., created, running, exited), port mappings, attached volumes, attached networks, redacted environment variables, and creation timestamp.
- **Image**: A local OCI container image template used to instantiate containers. Key attributes: unique ID, repository and tag reference(s), size, creation timestamp, and redacted inspection metadata.
- **Volume**: A named local persistent storage unit mountable by one or more containers. Key attributes: unique name, mount/driver metadata, labels, and creation timestamp.
- **Network**: A named local isolated virtual network connecting containers. Key attributes: unique ID, unique name, subnet/driver metadata, and isolation/DNS flags (container-to-network attachments are reported on Container details, and in-use networks remain protected from deletion).
- **Operation Result**: A standardized structured outcome returned by every tool invocation—either a typed success payload (message, resource identifier/details, optional pagination or truncation metadata) or a typed error payload (error category/code, human-readable message, actionable remediation hint).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A software developer interacting with an AI agent can provision a complete local database or application environment (pull or build image, create network/volume, create and start container, verify logs) in under 3 minutes without running manual container CLI commands.
- **SC-002**: 100% of resource creation, inspection, listing, lifecycle, log, exec, pull, build, and removal operations return strongly-typed, structured English success or error responses with zero unhandled exceptions or leaked host stack traces.
- **SC-003**: 100% of invalid requests (wildcards, path traversal, shell metacharacters, duplicate names, missing resources, in-use resource deletions, remote host attempts, or unconfirmed destructive actions) are deterministically rejected with actionable error messages before any unintended mutation occurs.
- **SC-004**: 100% of container inspection, image inspection, log retrieval, and command execution outputs redact sensitive credentials and stay strictly within configured pagination, line, and byte bounds.
- **SC-005**: Standard read and lifecycle operations (list, inspect, start, stop, restart, remove) respond within 2 seconds under normal local runtime conditions, and remain non-blocking while concurrent image pulls or inline builds are in progress.
- **SC-006**: AI agent developers can integrate and test every exposed tool solely from its published typed schemas and structured error contracts without requiring command-line output parsing or manual runtime workarounds.

## Assumptions

- **Local Rootless Environment**: The target workstation has Podman installed and configured in rootless mode with its local service available; managing Podman installation or starting the host service itself is outside the server's responsibilities.
- **Public Registries Only in v0**: Pulling images from Docker Hub (default for unqualified references) and other public OCI registries requires outbound network access on the host; authenticated private registry login management is deferred to a future version.
- **Inline Build Context**: Inline Dockerfile builds in v0 run against an isolated ephemeral context containing only the supplied Dockerfile text (ideal for base-image customization, package installation, and configuration layers); multi-file local host directory build contexts are deferred to a future version.
- **Container Startup Default**: Creating a container immediately starts it in detached mode by default so developer workflows such as "spin up a PostgreSQL database" complete in a single step; containers that run short-lived commands (such as `echo`) naturally transition to an exited state after completion while remaining inspectable for logs.
- **Sensible Default Bounds**: Conservative defaults (such as 100 default log lines, bounded collection page sizes, and configurable per-operation timeouts) will be externally configurable during deployment while enforcing safe upper caps.
- **English-Only Contracts**: Per project governance, all formal specifications, tool names, parameter descriptions, and error messages are in English even when end users converse with an AI agent in another language (the AI agent handles user-language translation).

## Out of Scope

- **Remote Podman Hosts**: Listing, creating, inspecting, or modifying resources on remote machines or remote Podman connections.
- **Rootful / Privileged Mode**: Running containers in rootful mode, escalating privileges, or connecting to privileged/rootful Podman services.
- **Interactive / Attached Container Sessions**: Creating or attaching to interactive TTY/stdin sessions (all containers operate in detached background mode, and `exec` is strictly non-interactive).
- **Wildcard and Bulk Operations**: Processing glob patterns (`*`, `?`) or bulk prune/delete-all actions without explicit individual resource identifiers.
- **Live Configuration Editing**: Modifying configuration properties of already-created containers in place (such as hot-changing ports, env vars, or live network attach/detach) — developers recreate containers with the desired configuration.
- **Host Filesystem Build Contexts & Private Registry Auth**: Mounting arbitrary local project directories as build contexts during `build` and managing private registry credentials (`login`/`logout`) are excluded from v0.
- **Automatic Image Pull on Container Creation**: Automatically downloading missing images when creating a container (the agent must explicitly pull or build the image first).
