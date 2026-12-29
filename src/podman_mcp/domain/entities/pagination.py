from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PaginationRequest:
    limit: int
    offset: int = 0


@dataclass(frozen=True, slots=True)
class Page[T]:
    items: tuple[T, ...]
    total: int
    limit: int
    offset: int
    returned: int
    has_more: bool
    next_offset: int | None
