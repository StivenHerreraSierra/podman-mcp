from __future__ import annotations

import ipaddress
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from podman_mcp.domain.exceptions import ValidationError
from podman_mcp.domain.value_objects.guards import validate_identifier_guards
from podman_mcp.domain.value_objects.identifiers import VolumeName

_MAX_CONTAINER_PATH_LEN = 1024
_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
_MAX_ENV_VALUE_BYTES = 16_384
_MAX_COMMAND_ARGS = 128
_MAX_COMMAND_ARG_BYTES = 4_096
_LABEL_KEY_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._/-]{0,127}$")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_MAX_LABEL_ENTRIES = 64
_MAX_LABEL_VALUE_BYTES = 1_024


@dataclass(frozen=True, slots=True)
class ContainerPath:
    value: str

    def __post_init__(self) -> None:
        validate_identifier_guards(self.value, field_name="container path", allow_root_slash=True)
        if not self.value.startswith("/"):
            raise ValidationError(
                f"Invalid container path '{self.value}': must be an absolute path starting with '/'."
            )
        if len(self.value) > _MAX_CONTAINER_PATH_LEN:
            raise ValidationError(
                f"Invalid container path: exceeds maximum length of {_MAX_CONTAINER_PATH_LEN} characters."
            )


@dataclass(frozen=True, slots=True)
class EnvVarKey:
    value: str

    def __post_init__(self) -> None:
        validate_identifier_guards(self.value, field_name="environment variable key")
        if not _ENV_KEY_RE.fullmatch(self.value):
            raise ValidationError(
                f"Invalid environment variable key '{self.value}': must match "
                "'^[A-Za-z_][A-Za-z0-9_]{0,127}$'."
            )


@dataclass(frozen=True, slots=True)
class EnvVarValue:
    value: str

    def __post_init__(self) -> None:
        if "\x00" in self.value:
            raise ValidationError("Invalid environment variable value: NUL bytes are prohibited.")
        if len(self.value.encode("utf-8")) > _MAX_ENV_VALUE_BYTES:
            raise ValidationError(
                f"Invalid environment variable value: exceeds maximum size of "
                f"{_MAX_ENV_VALUE_BYTES} bytes."
            )


@dataclass(frozen=True, slots=True)
class CommandArgs:
    args: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.args:
            raise ValidationError("Invalid command: must be a non-empty list of arguments.")
        if len(self.args) > _MAX_COMMAND_ARGS:
            raise ValidationError(
                f"Invalid command: exceeds maximum of {_MAX_COMMAND_ARGS} arguments."
            )
        for index, arg in enumerate(self.args):
            if not arg:
                raise ValidationError(
                    f"Invalid command: argument at index {index} must not be empty."
                )
            if "\x00" in arg:
                raise ValidationError(
                    f"Invalid command: argument at index {index} contains a NUL byte."
                )
            if len(arg.encode("utf-8")) > _MAX_COMMAND_ARG_BYTES:
                raise ValidationError(
                    f"Invalid command: argument at index {index} exceeds maximum size of "
                    f"{_MAX_COMMAND_ARG_BYTES} bytes."
                )

    @classmethod
    def from_sequence(cls, values: Sequence[str]) -> CommandArgs:
        return cls(tuple(values))


@dataclass(frozen=True, slots=True)
class PortMapping:
    container_port: int
    host_port: int
    protocol: Literal["tcp", "udp"] = "tcp"
    host_ip: str = "127.0.0.1"

    def __post_init__(self) -> None:
        if not (1 <= self.container_port <= 65_535):
            raise ValidationError(
                f"Invalid container_port {self.container_port}: must be between 1 and 65535."
            )
        if not (1 <= self.host_port <= 65_535):
            raise ValidationError(
                f"Invalid host_port {self.host_port}: must be between 1 and 65535."
            )
        if self.protocol not in ("tcp", "udp"):
            raise ValidationError(
                f"Invalid protocol '{self.protocol}': allowed values are 'tcp' or 'udp'."
            )
        try:
            ipaddress.ip_address(self.host_ip)
        except ValueError as exc:
            raise ValidationError(
                f"Invalid host_ip '{self.host_ip}': must be a valid IPv4 or IPv6 address literal."
            ) from exc

    @classmethod
    def create(
        cls,
        *,
        container_port: int,
        host_port: int,
        protocol: str = "tcp",
        host_ip: str = "127.0.0.1",
    ) -> PortMapping:
        normalized = protocol.lower()
        if normalized == "tcp":
            proto: Literal["tcp", "udp"] = "tcp"
        elif normalized == "udp":
            proto = "udp"
        else:
            raise ValidationError(
                f"Invalid protocol '{protocol}': allowed values are 'tcp' or 'udp'."
            )
        return cls(
            container_port=container_port,
            host_port=host_port,
            protocol=proto,
            host_ip=host_ip,
        )


@dataclass(frozen=True, slots=True)
class VolumeMount:
    volume_name: VolumeName
    target_path: ContainerPath
    read_only: bool = False


@dataclass(frozen=True, slots=True)
class LabelMap:
    items: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        if len(self.items) > _MAX_LABEL_ENTRIES:
            raise ValidationError(
                f"Invalid labels: exceeds maximum of {_MAX_LABEL_ENTRIES} label entries."
            )
        for key, value in self.items:
            validate_identifier_guards(key, field_name="label key")
            if not _LABEL_KEY_RE.fullmatch(key):
                raise ValidationError(
                    f"Invalid label key '{key}': must match '^[a-zA-Z0-9][a-zA-Z0-9._/-]{{0,127}}$'."
                )
            if _CONTROL_CHAR_RE.search(value):
                raise ValidationError(
                    f"Invalid label value for '{key}': control characters are prohibited."
                )
            if len(value.encode("utf-8")) > _MAX_LABEL_VALUE_BYTES:
                raise ValidationError(
                    f"Invalid label value for '{key}': exceeds maximum size of "
                    f"{_MAX_LABEL_VALUE_BYTES} bytes."
                )

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, str]) -> LabelMap:
        return cls(tuple(mapping.items()))

    def as_dict(self) -> dict[str, str]:
        return dict(self.items)
