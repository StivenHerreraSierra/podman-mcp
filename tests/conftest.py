from __future__ import annotations

import pytest

from podman_mcp.domain.services.pagination import PaginationService
from podman_mcp.domain.services.redactor import SecretRedactor


@pytest.fixture
def redactor() -> SecretRedactor:
    return SecretRedactor()


@pytest.fixture
def pagination_service() -> PaginationService:
    return PaginationService(default_page_limit=20, max_page_limit=100)
