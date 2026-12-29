from __future__ import annotations

import re
from dataclasses import dataclass

from podman_mcp.domain.exceptions import ValidationError
from podman_mcp.domain.value_objects.guards import validate_identifier_guards

_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")
_HEX_ID_RE = re.compile(r"^[a-fA-F0-9]{12,64}$")


def _validate_exact_name(value: str, *, field_name: str) -> None:
    validate_identifier_guards(value, field_name=field_name)
    if not _NAME_RE.fullmatch(value):
        raise ValidationError(
            f"Invalid {field_name} '{value}': must start with an alphanumeric character and "
            "contain only alphanumeric characters, '-', '_', or '.' (max 128 characters)."
        )


def _validate_id_or_name(value: str, *, field_name: str) -> None:
    validate_identifier_guards(value, field_name=field_name)
    if not (_NAME_RE.fullmatch(value) or _HEX_ID_RE.fullmatch(value)):
        raise ValidationError(
            f"Invalid {field_name} '{value}': provide an exact valid resource name or 12-64 "
            "character hexadecimal ID."
        )


@dataclass(frozen=True, slots=True)
class ContainerName:
    value: str

    def __post_init__(self) -> None:
        _validate_exact_name(self.value, field_name="container name")


@dataclass(frozen=True, slots=True)
class ContainerIdOrName:
    value: str

    def __post_init__(self) -> None:
        _validate_id_or_name(self.value, field_name="container identifier")


@dataclass(frozen=True, slots=True)
class VolumeName:
    value: str

    def __post_init__(self) -> None:
        _validate_exact_name(self.value, field_name="volume name")


@dataclass(frozen=True, slots=True)
class NetworkName:
    value: str

    def __post_init__(self) -> None:
        _validate_exact_name(self.value, field_name="network name")


@dataclass(frozen=True, slots=True)
class NetworkIdOrName:
    value: str

    def __post_init__(self) -> None:
        _validate_id_or_name(self.value, field_name="network identifier")
