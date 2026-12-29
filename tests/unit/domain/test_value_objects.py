from __future__ import annotations

import pytest

from podman_mcp.domain.exceptions import RemoteHostUnsupportedError, ValidationError
from podman_mcp.domain.value_objects.container_config import (
    CommandArgs,
    ContainerPath,
    EnvVarKey,
    EnvVarValue,
    LabelMap,
    PortMapping,
    VolumeMount,
)
from podman_mcp.domain.value_objects.guards import validate_identifier_guards
from podman_mcp.domain.value_objects.identifiers import (
    ContainerIdOrName,
    ContainerName,
    NetworkIdOrName,
    NetworkName,
    VolumeName,
)
from podman_mcp.domain.value_objects.images import (
    ImageBuildTag,
    ImageIdOrReference,
    ImageReference,
    InlineDockerfile,
)


class TestGlobalGuards:
    @pytest.mark.parametrize(
        "value",
        [
            "ssh://user@remote/run/podman.sock",
            "podman+ssh://host/run/podman.sock",
            "tcp://10.0.0.5:2375",
            "http://example.com/image",
            "https://ghcr.io/org/app",
            "unix:///run/podman/podman.sock",
            "admin@10.0.0.5:app",
        ],
    )
    def test_rejects_remote_host_uris_first(self, value: str) -> None:
        with pytest.raises(RemoteHostUnsupportedError):
            validate_identifier_guards(value, field_name="identifier")

    @pytest.mark.parametrize(
        "value",
        [
            "",
            "   ",
            " app",
            "app ",
            "my app",
            "app*",
            "app?",
            "app\x00name",
            "app\nname",
            ".",
            "..",
            "../etc",
            "a..b",
            "app;whoami",
            "app|cat",
            "app&id",
            "app$HOME",
            "app`id`",
            "app(1)",
            "app{1}",
            "app[1]",
            "app<in",
            "app>out",
            "app\\x",
            "app'x",
            'app"x',
            "app!x",
            "app~x",
        ],
    )
    def test_rejects_disallowed_characters_and_patterns(self, value: str) -> None:
        with pytest.raises(ValidationError):
            validate_identifier_guards(value, field_name="identifier")

    def test_allows_root_slash_only_when_explicitly_permitted(self) -> None:
        assert validate_identifier_guards("/", field_name="path", allow_root_slash=True) == "/"


class TestIdentifiers:
    @pytest.mark.parametrize("name", ["app", "postgres-dev", "web_1.local", "A9"])
    def test_valid_container_volume_network_names(self, name: str) -> None:
        assert ContainerName(name).value == name
        assert VolumeName(name).value == name
        assert NetworkName(name).value == name

    @pytest.mark.parametrize(
        "bad", ["", "-leading", "_leading", ".leading", "a" * 129, "a/b", "a*"]
    )
    def test_invalid_names(self, bad: str) -> None:
        with pytest.raises(ValidationError):
            ContainerName(bad)
        with pytest.raises(ValidationError):
            VolumeName(bad)
        with pytest.raises(ValidationError):
            NetworkName(bad)

    def test_id_or_name_accepts_hex_id_and_name(self) -> None:
        assert ContainerIdOrName("9f86d081884c").value == "9f86d081884c"
        assert ContainerIdOrName("app-1").value == "app-1"
        assert NetworkIdOrName("a1b2c3d4e5f6").value == "a1b2c3d4e5f6"
        assert NetworkIdOrName("dev-net").value == "dev-net"


class TestImageValueObjects:
    @pytest.mark.parametrize(
        ("raw", "expected_normalized"),
        [
            ("alpine", "docker.io/library/alpine:latest"),
            ("postgres:15", "docker.io/library/postgres:15"),
            ("bitnami/postgresql:15.4", "docker.io/bitnami/postgresql:15.4"),
            ("bitnami/postgresql", "docker.io/bitnami/postgresql:latest"),
            ("ghcr.io/org/app:v1.0", "ghcr.io/org/app:v1.0"),
            ("ghcr.io/org/app", "ghcr.io/org/app:latest"),
            ("localhost:5000/my/app:dev", "localhost:5000/my/app:dev"),
            (
                "docker.io/library/alpine@sha256:" + "a" * 64,
                "docker.io/library/alpine@sha256:" + "a" * 64,
            ),
        ],
    )
    def test_valid_image_reference_and_normalization(
        self, raw: str, expected_normalized: str
    ) -> None:
        ref = ImageReference(raw)
        assert ref.value == raw
        assert ref.normalized() == expected_normalized

    @pytest.mark.parametrize(
        "bad",
        ["", "postgres:*", "UPPER/image:1", "../alpine", "a" * 257, "alpine:"],
    )
    def test_invalid_image_reference(self, bad: str) -> None:
        with pytest.raises(ValidationError):
            ImageReference(bad)

    def test_remote_uri_in_image_reference(self) -> None:
        with pytest.raises(RemoteHostUnsupportedError):
            ImageReference("https://ghcr.io/org/app:v1")

    def test_image_id_or_reference(self) -> None:
        assert ImageIdOrReference("postgres:15").value == "postgres:15"
        digest = "sha256:" + "f" * 64
        assert ImageIdOrReference(digest).value == digest
        assert ImageIdOrReference("abcdef123456").value == "abcdef123456"

    def test_image_build_tag(self) -> None:
        tag = ImageBuildTag("local/api:dev-1")
        assert tag.name == "local/api"
        assert tag.tag == "dev-1"
        assert tag.value == "local/api:dev-1"

        with pytest.raises(ValidationError):
            ImageBuildTag("app")
        with pytest.raises(ValidationError):
            ImageBuildTag("app@sha256:" + "a" * 64)
        with pytest.raises(ValidationError):
            ImageBuildTag("app:*")

    def test_inline_dockerfile_validation(self) -> None:
        df = InlineDockerfile("FROM alpine:3.20\nRUN echo ok\n")
        assert "FROM alpine:3.20" in df.content

        with pytest.raises(ValidationError):
            InlineDockerfile("")
        with pytest.raises(ValidationError):
            InlineDockerfile("   \n\t  ")
        with pytest.raises(ValidationError):
            InlineDockerfile("RUN echo missing-from\n")
        with pytest.raises(ValidationError):
            InlineDockerfile("FROM alpine\n\x00bad")
        with pytest.raises(ValidationError):
            InlineDockerfile("FROM alpine\n" + "a" * 300, max_bytes=128)


class TestContainerConfigValueObjects:
    def test_container_path(self) -> None:
        assert ContainerPath("/").value == "/"
        assert ContainerPath("/var/lib/postgresql/data").value == "/var/lib/postgresql/data"
        with pytest.raises(ValidationError):
            ContainerPath("relative/path")
        with pytest.raises(ValidationError):
            ContainerPath("/app/../etc")
        with pytest.raises(ValidationError):
            ContainerPath("/" + "a" * 1025)

    def test_env_var_key_and_value(self) -> None:
        assert EnvVarKey("POSTGRES_USER").value == "POSTGRES_USER"
        with pytest.raises(ValidationError):
            EnvVarKey("1BAD")
        with pytest.raises(ValidationError):
            EnvVarKey("KEY=VAL")

        assert EnvVarValue("hello world; semi=ok").value == "hello world; semi=ok"
        with pytest.raises(ValidationError):
            EnvVarValue("bad\x00val")
        with pytest.raises(ValidationError):
            EnvVarValue("x" * 16_385)

    def test_command_args(self) -> None:
        cmd = CommandArgs.from_sequence(["echo", "Hello, world!"])
        assert cmd.args == ("echo", "Hello, world!")
        with pytest.raises(ValidationError):
            CommandArgs.from_sequence([])
        with pytest.raises(ValidationError):
            CommandArgs.from_sequence(["echo", ""])
        with pytest.raises(ValidationError):
            CommandArgs.from_sequence(["echo", "bad\x00arg"])
        with pytest.raises(ValidationError):
            CommandArgs.from_sequence(["a"] * 129)

    def test_port_mapping(self) -> None:
        pm = PortMapping.create(container_port=5432, host_port=5432)
        assert pm.protocol == "tcp"
        assert pm.host_ip == "127.0.0.1"

        pm_v6 = PortMapping.create(container_port=80, host_port=8080, protocol="udp", host_ip="::1")
        assert pm_v6.protocol == "udp"
        assert pm_v6.host_ip == "::1"

        with pytest.raises(ValidationError):
            PortMapping.create(container_port=0, host_port=8080)
        with pytest.raises(ValidationError):
            PortMapping.create(container_port=80, host_port=70000)
        with pytest.raises(ValidationError):
            PortMapping.create(container_port=80, host_port=8080, protocol="icmp")
        with pytest.raises(ValidationError):
            PortMapping.create(container_port=80, host_port=8080, host_ip="not-an-ip")

    def test_volume_mount(self) -> None:
        vm = VolumeMount(
            volume_name=VolumeName("pg_data"),
            target_path=ContainerPath("/var/lib/postgresql/data"),
            read_only=True,
        )
        assert vm.volume_name.value == "pg_data"
        assert vm.read_only is True

        with pytest.raises(ValidationError):
            VolumeName("/etc/passwd")

    def test_label_map(self) -> None:
        labels = LabelMap.from_mapping({"env": "dev", "com.example.team": "core"})
        assert labels.as_dict() == {"env": "dev", "com.example.team": "core"}

        with pytest.raises(ValidationError):
            LabelMap.from_mapping({"bad..key": "val"})
        with pytest.raises(ValidationError):
            LabelMap.from_mapping({"ok": "bad\x00val"})
        with pytest.raises(ValidationError):
            LabelMap.from_mapping({f"k{i}": "v" for i in range(65)})
