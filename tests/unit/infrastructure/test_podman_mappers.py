from __future__ import annotations

from podman_mcp.domain.entities.container import ContainerCreateSpec, ContainerState
from podman_mcp.domain.value_objects.container_config import (
    CommandArgs,
    ContainerPath,
    PortMapping,
    VolumeMount,
)
from podman_mcp.domain.value_objects.identifiers import ContainerName, NetworkName, VolumeName
from podman_mcp.domain.value_objects.images import ImageReference
from podman_mcp.infrastructure.podman.mappers import (
    build_container_create_payload,
    map_container_details,
    map_container_summary,
    map_image_details,
    map_image_summary,
    map_network_details,
    map_network_summary,
    map_volume_details,
    map_volume_summary,
)


class TestContainerMappers:
    def test_maps_container_summary(self) -> None:
        raw = {
            "Id": "1234567890abcdef1234567890abcdef",
            "Names": ["/app"],
            "Image": "postgres:15",
            "State": "running",
            "Status": "Up 2 minutes",
            "Ports": [
                {
                    "host_ip": "127.0.0.1",
                    "host_port": 5432,
                    "container_port": 5432,
                    "protocol": "tcp",
                }
            ],
            "Created": 1735689600,
        }
        summary = map_container_summary(raw)
        assert summary.short_id == "1234567890ab"
        assert summary.name == "app"
        assert summary.state is ContainerState.RUNNING
        assert len(summary.ports) == 1
        assert summary.ports[0].host_port == 5432

    def test_maps_container_details_omitting_host_bind_paths(self) -> None:
        raw = {
            "Id": "abcdef1234567890abcdef1234567890",
            "Name": "/app",
            "ImageName": "postgres:15",
            "Image": "sha256:" + "1" * 64,
            "Created": "2026-01-01T00:00:00Z",
            "RestartCount": 2,
            "State": {
                "Status": "running",
                "Running": True,
                "ExitCode": 0,
                "StartedAt": "2026-01-01T00:00:01Z",
                "FinishedAt": "0001-01-01T00:00:00Z",
            },
            "Config": {
                "Cmd": ["postgres"],
                "Env": ["APP_ENV=dev", "SECRET=val"],
                "Labels": {"env": "dev"},
            },
            "Mounts": [
                {
                    "Type": "volume",
                    "Name": "pg_data",
                    "Source": "/home/alice/.local/share/containers/storage/volumes/pg_data/_data",
                    "Destination": "/var/lib/postgresql/data",
                    "RW": True,
                },
                {
                    "Type": "bind",
                    "Source": "/home/alice/secret-host-dir",
                    "Destination": "/mnt",
                    "RW": False,
                },
            ],
            "NetworkSettings": {
                "Ports": {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "5432"}]},
                "Networks": {
                    "dev-net": {"IPAddress": "10.89.0.2", "Aliases": ["app"]},
                },
            },
        }
        details = map_container_details(raw)
        assert details.name == "app"
        assert details.state is ContainerState.RUNNING
        assert details.env == {"APP_ENV": "dev", "SECRET": "val"}
        assert details.finished_at is None
        assert len(details.volumes) == 1
        assert details.volumes[0].name == "pg_data"
        assert details.volumes[0].read_only is False
        assert details.networks[0].network_name == "dev-net"
        assert details.networks[0].ip_address == "10.89.0.2"

    def test_builds_spec_generator_payload(self) -> None:
        spec = ContainerCreateSpec(
            name=ContainerName("app"),
            image=ImageReference("postgres:15"),
            command=CommandArgs.from_sequence(["echo", "hi"]),
            ports=(PortMapping.create(container_port=5432, host_port=5432),),
            env={"APP_ENV": "dev"},
            volumes=(
                VolumeMount(
                    volume_name=VolumeName("pg_data"),
                    target_path=ContainerPath("/data"),
                    read_only=True,
                ),
            ),
            network=NetworkName("dev-net"),
            start=True,
        )
        payload = build_container_create_payload(spec)
        assert payload["name"] == "app"
        assert payload["image"] == "postgres:15"
        assert payload["command"] == ["echo", "hi"]
        assert payload["env"] == {"APP_ENV": "dev"}
        assert payload["portmappings"] == [
            {
                "host_ip": "127.0.0.1",
                "host_port": 5432,
                "container_port": 5432,
                "protocol": "tcp",
            }
        ]
        assert payload["volumes"] == [{"Name": "pg_data", "Dest": "/data", "Options": ["ro"]}]
        assert payload["networks"] == {"dev-net": {}}


class TestImageMappers:
    def test_maps_image_summary_and_details(self) -> None:
        summary = map_image_summary(
            {
                "Id": "sha256:" + "1" * 64,
                "RepoTags": ["postgres:15"],
                "Size": 99999,
                "Created": 1735689600,
            }
        )
        assert summary.short_id == "1" * 12
        assert summary.repo_tags == ("postgres:15",)
        assert summary.size_bytes == 99999

        details = map_image_details(
            {
                "Id": "sha256:" + "2" * 64,
                "RepoTags": ["postgres:15"],
                "RepoDigests": ["docker.io/library/postgres@sha256:" + "3" * 64],
                "Size": 50000,
                "Created": "2026-01-01T00:00:00Z",
                "Architecture": "amd64",
                "Os": "linux",
                "Config": {
                    "Entrypoint": ["docker-entrypoint.sh"],
                    "Cmd": ["postgres"],
                    "ExposedPorts": {"5432/tcp": {}},
                    "Env": ["PG_MAJOR=15"],
                    "Labels": {"org.opencontainers.image.title": "postgres"},
                },
            }
        )
        assert details.architecture == "amd64"
        assert details.exposed_ports == ("5432/tcp",)
        assert details.env == {"PG_MAJOR": "15"}


class TestVolumeAndNetworkMappers:
    def test_volume_mappers_omit_raw_host_mountpoint(self) -> None:
        raw = {
            "Name": "pg_data",
            "Driver": "local",
            "Scope": "local",
            "Anonymous": False,
            "Mountpoint": "/home/alice/.local/share/containers/storage/volumes/pg_data/_data",
            "Labels": {"env": "dev"},
            "Options": {"type": "none"},
            "CreatedAt": "2026-01-01T00:00:00Z",
        }
        summary = map_volume_summary(raw)
        details = map_volume_details(raw)
        assert summary.name == "pg_data"
        assert details.name == "pg_data"
        assert not hasattr(summary, "mountpoint")
        assert not hasattr(details, "mountpoint")

    def test_network_mappers(self) -> None:
        raw = {
            "id": "abcdef123456",
            "name": "dev-net",
            "driver": "bridge",
            "subnets": [{"subnet": "10.89.0.0/24", "gateway": "10.89.0.1"}],
            "internal": True,
            "dns_enabled": True,
            "ipv6_enabled": False,
            "labels": {"env": "dev"},
            "options": {"mtu": "1500"},
            "created": "2026-01-01T00:00:00Z",
        }
        summary = map_network_summary(raw)
        details = map_network_details(raw)
        assert summary.name == "dev-net"
        assert summary.subnets[0].subnet == "10.89.0.0/24"
        assert details.labels == {"env": "dev"}
        assert details.ipv6_enabled is False
