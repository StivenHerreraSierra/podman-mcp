from __future__ import annotations

import re
from dataclasses import dataclass

from podman_mcp.domain.exceptions import ValidationError
from podman_mcp.domain.value_objects.guards import validate_identifier_guards

_MAX_IMAGE_REF_LEN = 256
_REGISTRY_RE = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?(?::[0-9]{1,5})?$")
_REPO_SEGMENT_RE = re.compile(r"^[a-z0-9]+(?:[._-][a-z0-9]+)*$")
_TAG_RE = re.compile(r"^[a-zA-Z0-9_][a-zA-Z0-9._-]{0,127}$")
_DIGEST_RE = re.compile(r"^sha256:[a-f0-9]{64}$")
_IMAGE_ID_RE = re.compile(r"^(?:sha256:)?[a-fA-F0-9]{12,64}$")
_FROM_DIRECTIVE_RE = re.compile(r"(?im)^\s*FROM\s+\S+")


def _split_image_reference(
    raw: str,
) -> tuple[str | None, str, str | None, str | None]:
    """Parse an OCI image reference into (registry, repository, tag, digest)."""
    if len(raw) > _MAX_IMAGE_REF_LEN:
        raise ValidationError(
            f"Invalid image reference: exceeds maximum length of {_MAX_IMAGE_REF_LEN} characters."
        )

    body = raw
    digest: str | None = None
    if "@" in body:
        body, digest_part = body.split("@", 1)
        if not _DIGEST_RE.fullmatch(digest_part):
            raise ValidationError(
                f"Invalid image reference '{raw}': digest must match 'sha256:<64 hex chars>'."
            )
        digest = digest_part

    # Separate optional :tag from the final path segment (ignoring registry :port)
    tag: str | None = None
    last_slash = body.rfind("/")
    colon_after_slash = body.find(":", last_slash + 1)
    if colon_after_slash != -1:
        tag_part = body[colon_after_slash + 1 :]
        body = body[:colon_after_slash]
        if not _TAG_RE.fullmatch(tag_part):
            raise ValidationError(f"Invalid image reference '{raw}': invalid tag '{tag_part}'.")
        tag = tag_part

    if not body:
        raise ValidationError(f"Invalid image reference '{raw}': missing repository name.")

    parts = body.split("/")
    registry: str | None = None
    repo_parts = parts
    if len(parts) > 1 and ("." in parts[0] or ":" in parts[0] or parts[0] == "localhost"):
        if not _REGISTRY_RE.fullmatch(parts[0]):
            raise ValidationError(
                f"Invalid image reference '{raw}': invalid registry host '{parts[0]}'."
            )
        registry = parts[0]
        repo_parts = parts[1:]

    if not repo_parts or any(not _REPO_SEGMENT_RE.fullmatch(seg) for seg in repo_parts):
        raise ValidationError(
            f"Invalid image reference '{raw}': repository path must contain lowercase "
            "alphanumeric segments separated by '/'."
        )

    return registry, "/".join(repo_parts), tag, digest


@dataclass(frozen=True, slots=True)
class ImageReference:
    value: str

    def __post_init__(self) -> None:
        validate_identifier_guards(self.value, field_name="image reference")
        _split_image_reference(self.value)

    def normalized(self) -> str:
        """Normalize unqualified references to Docker Hub per FR-021."""
        registry, repo, tag, digest = _split_image_reference(self.value)
        if registry is None:
            resolved_registry = "docker.io"
            resolved_repo = f"library/{repo}" if "/" not in repo else repo
        else:
            resolved_registry = registry
            resolved_repo = repo

        base = f"{resolved_registry}/{resolved_repo}"
        if tag is not None and digest is not None:
            return f"{base}:{tag}@{digest}"
        if digest is not None:
            return f"{base}@{digest}"
        if tag is not None:
            return f"{base}:{tag}"
        return f"{base}:latest"


@dataclass(frozen=True, slots=True)
class ImageIdOrReference:
    value: str

    def __post_init__(self) -> None:
        validate_identifier_guards(self.value, field_name="image identifier")
        if _IMAGE_ID_RE.fullmatch(self.value):
            return
        _split_image_reference(self.value)


@dataclass(frozen=True, slots=True)
class ImageBuildTag:
    value: str

    def __post_init__(self) -> None:
        validate_identifier_guards(self.value, field_name="image build tag")
        if "@" in self.value:
            raise ValidationError(
                f"Invalid image build tag '{self.value}': digests are not allowed for build tags; "
                "use 'name:tag'."
            )
        _registry, _repo, tag, _digest = _split_image_reference(self.value)
        if tag is None:
            raise ValidationError(
                f"Invalid image build tag '{self.value}': explicit 'name:tag' format is required."
            )

    @property
    def name(self) -> str:
        registry, repo, _tag, _digest = _split_image_reference(self.value)
        return f"{registry}/{repo}" if registry is not None else repo

    @property
    def tag(self) -> str:
        _registry, _repo, tag, _digest = _split_image_reference(self.value)
        assert tag is not None
        return tag


@dataclass(frozen=True, slots=True)
class InlineDockerfile:
    content: str
    max_bytes: int = 262_144

    def __post_init__(self) -> None:
        if "\x00" in self.content:
            raise ValidationError("Invalid Dockerfile: NUL bytes are prohibited.")
        if not self.content.strip():
            raise ValidationError("Invalid Dockerfile: content must not be empty.")
        encoded_size = len(self.content.encode("utf-8"))
        if encoded_size > self.max_bytes:
            raise ValidationError(
                f"Invalid Dockerfile: size {encoded_size} bytes exceeds maximum allowed "
                f"{self.max_bytes} bytes."
            )
        if not _FROM_DIRECTIVE_RE.search(self.content):
            raise ValidationError(
                "Invalid Dockerfile: must contain at least one 'FROM <image>' instruction."
            )
