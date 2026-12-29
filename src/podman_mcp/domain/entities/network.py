from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class NetworkSubnet:
    subnet: str
    gateway: str | None


@dataclass(frozen=True, slots=True)
class NetworkSummary:
    id: str
    name: str
    driver: str
    subnets: tuple[NetworkSubnet, ...]
    internal: bool
    dns_enabled: bool
    created_at: datetime | None


@dataclass(frozen=True, slots=True)
class NetworkDetails:
    id: str
    name: str
    driver: str
    subnets: tuple[NetworkSubnet, ...]
    internal: bool
    dns_enabled: bool
    created_at: datetime | None
    labels: dict[str, str]
    options: dict[str, str]
    ipv6_enabled: bool
