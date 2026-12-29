from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class ImageSummary:
    id: str
    short_id: str
    repo_tags: tuple[str, ...]
    size_bytes: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ImageDetails:
    id: str
    short_id: str
    repo_tags: tuple[str, ...]
    repo_digests: tuple[str, ...]
    size_bytes: int
    created_at: datetime
    architecture: str
    os: str
    entrypoint: tuple[str, ...]
    cmd: tuple[str, ...]
    exposed_ports: tuple[str, ...]
    env: dict[str, str]
    labels: dict[str, str]


@dataclass(frozen=True, slots=True)
class PullImageResult:
    id: str
    short_id: str
    reference: str
    normalized_reference: str


@dataclass(frozen=True, slots=True)
class BuildImageResult:
    id: str
    short_id: str
    name: str
    tag: str
    reference: str
