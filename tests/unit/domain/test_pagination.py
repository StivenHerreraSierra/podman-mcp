from __future__ import annotations

import pytest

from podman_mcp.domain.exceptions import ValidationError
from podman_mcp.domain.services.pagination import PaginationService


class TestPaginationService:
    def test_applies_default_limit_and_computes_metadata(self) -> None:
        service = PaginationService(default_page_limit=2, max_page_limit=5)
        req = service.create_request(limit=None, offset=0)
        page = service.paginate(["a", "b", "c", "d", "e"], req)

        assert page.items == ("a", "b")
        assert page.total == 5
        assert page.limit == 2
        assert page.offset == 0
        assert page.returned == 2
        assert page.has_more is True
        assert page.next_offset == 2

    def test_last_page_has_no_more_items(self) -> None:
        service = PaginationService(default_page_limit=20, max_page_limit=100)
        req = service.create_request(limit=3, offset=3)
        page = service.paginate([1, 2, 3, 4, 5], req)

        assert page.items == (4, 5)
        assert page.total == 5
        assert page.returned == 2
        assert page.has_more is False
        assert page.next_offset is None

    def test_offset_beyond_total_returns_empty_page(self) -> None:
        service = PaginationService(default_page_limit=20, max_page_limit=100)
        req = service.create_request(limit=10, offset=50)
        page = service.paginate(["x"], req)

        assert page.items == ()
        assert page.total == 1
        assert page.returned == 0
        assert page.has_more is False
        assert page.next_offset is None

    @pytest.mark.parametrize(("limit", "offset"), [(0, 0), (-1, 0), (101, 0), (10, -1)])
    def test_rejects_invalid_limit_or_offset(self, limit: int, offset: int) -> None:
        service = PaginationService(default_page_limit=20, max_page_limit=100)
        with pytest.raises(ValidationError):
            service.create_request(limit=limit, offset=offset)
