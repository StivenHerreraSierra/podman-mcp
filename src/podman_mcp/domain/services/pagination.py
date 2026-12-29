from __future__ import annotations

from collections.abc import Sequence
from typing import TypeVar

from podman_mcp.domain.entities.pagination import Page, PaginationRequest
from podman_mcp.domain.exceptions import ValidationError

T = TypeVar("T")


class PaginationService:
    """Deterministic bounded pagination service with injected limits."""

    def __init__(self, *, default_page_limit: int = 20, max_page_limit: int = 100) -> None:
        if default_page_limit < 1 or max_page_limit < default_page_limit:
            raise ValidationError(
                "Invalid pagination bounds: require 1 <= default_page_limit <= max_page_limit."
            )
        self._default_page_limit = default_page_limit
        self._max_page_limit = max_page_limit

    @property
    def default_page_limit(self) -> int:
        return self._default_page_limit

    @property
    def max_page_limit(self) -> int:
        return self._max_page_limit

    def create_request(self, *, limit: int | None = None, offset: int = 0) -> PaginationRequest:
        effective_limit = self._default_page_limit if limit is None else limit
        if effective_limit < 1 or effective_limit > self._max_page_limit:
            raise ValidationError(
                f"Invalid limit {effective_limit}: must be between 1 and {self._max_page_limit}.",
                hint=f"Provide a limit between 1 and {self._max_page_limit}.",
            )
        if offset < 0:
            raise ValidationError(
                f"Invalid offset {offset}: must be greater than or equal to 0.",
                hint="Provide a non-negative integer offset.",
            )
        return PaginationRequest(limit=effective_limit, offset=offset)

    def paginate(self, items: Sequence[T], request: PaginationRequest) -> Page[T]:
        total = len(items)
        sliced = tuple(items[request.offset : request.offset + request.limit])
        returned = len(sliced)
        has_more = (request.offset + returned) < total
        next_offset = (request.offset + returned) if has_more else None
        return Page(
            items=sliced,
            total=total,
            limit=request.limit,
            offset=request.offset,
            returned=returned,
            has_more=has_more,
            next_offset=next_offset,
        )
