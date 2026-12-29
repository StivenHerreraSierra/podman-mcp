from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class VolumeSummary:
    name: str
    driver: str
    scope: str
    anonymous: bool
    created_at: datetime | None


@dataclass(frozen=True, slots=True)
class VolumeDetails:
    name: str
    driver: str
    scope: str
    anonymous: bool
    labels: dict[str, str]
    options: dict[str, str]
    created_at: datetime | None
