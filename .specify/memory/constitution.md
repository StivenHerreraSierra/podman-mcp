<!--
Sync Impact Report
- Version change: 1.0.0 → 1.0.1 (PATCH: clarify Principle II input validation rules to distinguish identifier/path/key parameters from non-shell-interpolated structured payload parameters without weakening security)
- Modified principles: II. Strict Input Validation & Typed Contracts (NON-NEGOTIABLE) — updated second bullet
- Added sections: None
- Removed sections: None
- Follow-up TODOs: None
-->

# Podman MCP Server Constitution

## Core Principles

### I. Rootless Security & Safe Execution (NON-NEGOTIABLE)
- The server MUST connect exclusively to the Podman API/socket in **rootless** mode. Rootful sockets and privilege escalation are prohibited.
- Direct shell execution (`shell=True`, subprocess string interpolation, or invoking arbitrary CLI commands) is strictly prohibited. All container interactions MUST go through the Podman API/socket adapter.
- Destructive operations (e.g., stop, remove, prune) MUST require explicit target identifiers (no wildcards) and an explicit confirmation parameter.
- Sensitive data (passwords, API keys, tokens, secrets, and sensitive container environment variables) MUST be redacted or filtered before returning container inspections, configs, or logs to the MCP client.

### II. Strict Input Validation & Typed Contracts (NON-NEGOTIABLE)
- All tool inputs, outputs, and error responses MUST be defined using strongly typed data models/schemas.
- Every input parameter MUST be validated against type-specific rules: OCI/Podman identifiers, container paths, and env/label keys MUST match strict allowlists and reject wildcards, path traversal sequences (`..`), control characters, and shell metacharacters; structured payload parameters (explicit argv command arrays, environment variable values, and inline Dockerfile content) MUST never be shell-interpolated on the host and MUST reject NUL bytes and oversized or structurally invalid payloads.
- Silent failures are prohibited. Every failure crossing the MCP boundary MUST return a structured, actionable error model without exposing raw stack traces, internal file paths, or sensitive host details.

### III. Hexagonal Architecture & Clean Code
- The codebase MUST strictly follow **Hexagonal Architecture (Ports & Adapters)** organized into three layers with inward-only dependencies:
  - **`domain`** (innermost core): Business entities/models, port interfaces, domain exceptions, and use cases. Zero dependencies on `infrastructure`, `application`, external libraries, Podman clients, or MCP SDKs.
  - **`infrastructure`**: Driven adapters (Podman API/socket client), infrastructure models/mappers, infrastructure exceptions, and driving entrypoints (MCP tool handlers and schemas). Depends ONLY on `domain`.
  - **`application`** (outermost layer / composition root): Server bootstrap, external configuration and environment variable loading, logging setup, and dependency wiring between `infrastructure` and `domain`. Depends on `domain` and `infrastructure`.
- All external communication MUST pass through domain-defined port interfaces implemented by infrastructure adapters.
- Code MUST adhere to Clean Code and SOLID principles: single-responsibility modules and use cases, small cohesive functions, explicit naming, immutable/validated domain models, and no business logic inside entrypoints or adapters.

### IV. Non-Blocking Asynchronous Execution & Timeouts
- All MCP tool entrypoints, domain use cases, port interfaces, and Podman API/socket adapters MUST use non-blocking asynchronous I/O. Blocking network, socket, or subprocess calls on the main event loop are prohibited.
- Independent tool invocations MUST execute concurrently without global blocking locks so that fast requests complete without waiting on slower Podman calls.
- Every external call to Podman MUST enforce explicit, configurable timeouts and support cooperative cancellation when a client cancels an in-flight request.
- Long-running operations (e.g., image pulls or prune operations) MUST NOT block indefinitely; when supported by the client (`progressToken`), they SHOULD emit MCP progress notifications, and operations expected to exceed standard request timeouts MUST be explicitly designed in their feature specification as bounded or deferred tasks.

### V. Test-Driven Development (NON-NEGOTIABLE)
- Development MUST follow a strict TDD workflow (Red-Green-Refactor): failing unit tests MUST be written and approved before implementing production code.
- Every MCP tool and use case MUST have asynchronous unit tests covering, at minimum:
  1. A **success** (happy path) case.
  2. A **domain/validation error** case (e.g., invalid input, resource not found, invalid container state).
  3. A **system/infrastructure exception** case (e.g., unreachable Podman socket, timeout, unexpected API error).
- Unit tests MUST run completely isolated from a live Podman daemon using in-memory fakes or mocks. Tests against a real Podman instance belong in a separate integration test suite.

### VI. Context Protection & Bounded Outputs
- Every tool returning collections (e.g., containers, images, volumes, networks) MUST support pagination and a `limit` parameter with conservative defaults and enforced upper bounds.
- Tools returning potentially large or streaming payloads (e.g., container logs) MUST enforce default line (`tail`) and/or byte-size caps to protect the consuming LLM's context window.

### VII. Externalized Configuration & Transport Hygiene
- All connection details and operational settings (Podman socket URI/path, timeouts, pagination defaults, log levels) MUST be configurable via environment variables or external configuration files. Hardcoded endpoints or secrets are prohibited.
- Operational logs MUST be structured and written exclusively to `stderr` (or a configured non-stdout sink). Writing logs or debug output to `stdout` is strictly prohibited to preserve MCP `stdio` JSON-RPC framing.

### VIII. Standard Library First & Dependency Discipline
- Built-in/standard library capabilities MUST be preferred over third-party packages whenever they cleanly solve the requirement.
- External dependencies are restricted to core architectural needs (e.g., MCP SDK, schema validation, async Podman/Unix-socket HTTP client) and MUST be explicitly justified and approved during the planning phase before being added.

### IX. English-Only Standard
- All source code, identifiers, schemas, tool descriptions, error messages, logs, tests, specifications, and documentation MUST be written in clear, concise English.

## Quality Gates

Before marking any task or feature as complete, the following automated checks MUST pass with zero errors:
1. **Linting & Formatting**: Code conforms to configured style and lint rules.
2. **Static Type Checking**: Strict type verification passes across all layers.
3. **Async Unit Test Suite**: All unit tests execute asynchronously in isolation (no live Podman socket required) and cover happy paths, domain/validation errors, and infrastructure/timeout exceptions.
4. **Contract & Architecture Check**: Tool schemas match typed models, `domain` has zero imports from `infrastructure` or `application`, and `infrastructure` does not import from `application`.

## Governance

- **Precedence**: This constitution supersedes all specifications, implementation plans, and task lists. If a spec or plan conflicts with any principle here, the constitution prevails.
- **Amendments**: Any proposed amendment MUST document its rationale, impact on existing specifications or plans, and migration steps (if breaking), and MUST increment the constitution version and update `Last Amended` before approval.
- **Exceptions**: Any temporary deviation requires an explicit justification documented in the feature plan and a follow-up removal condition.
- **Compliance Review**: Every feature specification, implementation plan, task list, and pull request MUST be verified against this constitution and all automated Quality Gates prior to approval or merge.
- **Versioning**:
  - `MAJOR`: Removing or weakening a `NON-NEGOTIABLE` principle.
  - `MINOR`: Adding a new principle or tightening an existing rule.
  - `PATCH`: Clarifications or wording improvements with no semantic change.

**Version**: 1.0.1 | **Ratified**: 2026-12-20 | **Last Amended**: 2026-12-24
