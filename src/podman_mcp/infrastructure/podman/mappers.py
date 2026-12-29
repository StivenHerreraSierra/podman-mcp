from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from podman_mcp.domain.entities.container import (
    ContainerCreateSpec,
    ContainerDetails,
    ContainerNetworkAttachment,
    ContainerState,
    ContainerSummary,
    PortBinding,
    VolumeMountInfo,
)
from podman_mcp.domain.entities.image import ImageDetails, ImageSummary
from podman_mcp.domain.entities.network import NetworkDetails, NetworkSubnet, NetworkSummary
from podman_mcp.domain.entities.volume import VolumeDetails, VolumeSummary

_FRACTIONAL_SECONDS_RE = re.compile(r"(\.\d{6})\d+")


def parse_timestamp(value: Any) -> datetime | None:
    """Parse Podman epoch or RFC3339/nanosecond timestamps into UTC datetime."""
    if value is None or value == "" or value == 0:
        return None
    if isinstance(value, (int, float)):
        if value <= 0:
            return None
        return datetime.fromtimestamp(float(value), tz=UTC)
    if isinstance(value, str):
        text = value.strip()
        if not text or text.startswith("0001-01-01"):
            return None
        normalized = _FRACTIONAL_SECONDS_RE.sub(r"\1", text)
        if normalized.endswith("Z"):
            normalized = normalized[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(normalized)
        except ValueError:
            return None
        return dt.astimezone(UTC) if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    return None


def _strip_leading_slash(name: str) -> str:
    return name[1:] if name.startswith("/") else name


def _parse_env_list(raw_env: Any) -> dict[str, str]:
    result: dict[str, str] = {}
    if not isinstance(raw_env, list):
        return result
    for entry in raw_env:
        if not isinstance(entry, str):
            continue
        if "=" in entry:
            key, value = entry.split("=", 1)
            result[key] = value
        elif entry:
            result[entry] = ""
    return result


def _parse_summary_ports(raw_ports: Any) -> tuple[PortBinding, ...]:
    if not isinstance(raw_ports, list):
        return ()
    bindings: list[PortBinding] = []
    for item in raw_ports:
        if not isinstance(item, Mapping):
            continue
        container_port = int(item.get("container_port") or item.get("PrivatePort") or 0)
        host_port = int(item.get("host_port") or item.get("PublicPort") or 0)
        if container_port <= 0:
            continue
        host_ip = str(item.get("host_ip") or item.get("IP") or "127.0.0.1")
        protocol = str(item.get("protocol") or item.get("Type") or "tcp").lower()
        bindings.append(
            PortBinding(
                host_ip=host_ip,
                host_port=host_port,
                container_port=container_port,
                protocol=protocol,
            )
        )
    return tuple(bindings)


def _parse_inspect_ports(raw_ports: Any) -> tuple[PortBinding, ...]:
    if not isinstance(raw_ports, Mapping):
        return ()
    bindings: list[PortBinding] = []
    for port_key, mappings in raw_ports.items():
        if not isinstance(port_key, str) or not isinstance(mappings, list):
            continue
        port_str, _, proto = port_key.partition("/")
        try:
            container_port = int(port_str)
        except ValueError:
            continue
        protocol = (proto or "tcp").lower()
        for entry in mappings:
            if not isinstance(entry, Mapping):
                continue
            host_ip = str(entry.get("HostIp") or "127.0.0.1")
            raw_host_port = entry.get("HostPort")
            try:
                host_port = int(raw_host_port) if raw_host_port is not None else 0
            except (TypeError, ValueError):
                host_port = 0
            bindings.append(
                PortBinding(
                    host_ip=host_ip,
                    host_port=host_port,
                    container_port=container_port,
                    protocol=protocol,
                )
            )
    return tuple(bindings)


def map_container_summary(raw: Mapping[str, Any]) -> ContainerSummary:
    full_id = str(raw.get("Id") or "")
    names = raw.get("Names")
    if isinstance(names, list) and names:
        name = _strip_leading_slash(str(names[0]))
    else:
        name = _strip_leading_slash(str(raw.get("Name") or full_id[:12]))
    created_at = parse_timestamp(
        raw.get("Created") or raw.get("CreatedAt")
    ) or datetime.fromtimestamp(0, tz=UTC)
    state_raw = raw.get("State")
    if isinstance(state_raw, Mapping):
        state = ContainerState.from_raw(str(state_raw.get("Status") or ""))
    else:
        state = ContainerState.from_raw(str(state_raw or ""))
    return ContainerSummary(
        id=full_id,
        short_id=full_id[:12],
        name=name,
        image=str(raw.get("Image") or ""),
        state=state,
        status=str(raw.get("Status") or state.value),
        ports=_parse_summary_ports(raw.get("Ports")),
        created_at=created_at,
    )


def map_container_details(raw: Mapping[str, Any]) -> ContainerDetails:
    full_id = str(raw.get("Id") or "")
    name = _strip_leading_slash(str(raw.get("Name") or full_id[:12]))
    raw_state = raw.get("State")
    state_obj: Mapping[str, Any] = raw_state if isinstance(raw_state, Mapping) else {}
    raw_config = raw.get("Config")
    config_obj: Mapping[str, Any] = raw_config if isinstance(raw_config, Mapping) else {}
    raw_net = raw.get("NetworkSettings")
    net_settings: Mapping[str, Any] = raw_net if isinstance(raw_net, Mapping) else {}

    state = ContainerState.from_raw(str(state_obj.get("Status") or ""))
    running = bool(state_obj.get("Running", state is ContainerState.RUNNING))
    raw_exit = state_obj.get("ExitCode")
    exit_code = int(raw_exit) if isinstance(raw_exit, int) and not running else None

    raw_cmd = config_obj.get("Cmd")
    command = tuple(str(arg) for arg in raw_cmd) if isinstance(raw_cmd, list) else ()

    raw_labels = config_obj.get("Labels")
    labels = (
        {str(k): str(v) for k, v in raw_labels.items()} if isinstance(raw_labels, Mapping) else {}
    )

    # Map only named Podman volumes; omit raw host bind mount paths (FR-003).
    volumes: list[VolumeMountInfo] = []
    raw_mounts = raw.get("Mounts")
    if isinstance(raw_mounts, list):
        for mount in raw_mounts:
            if not isinstance(mount, Mapping):
                continue
            mount_type = str(mount.get("Type") or "").lower()
            vol_name = str(mount.get("Name") or "")
            if mount_type != "volume" or not vol_name:
                continue
            target_path = str(mount.get("Destination") or "")
            rw = bool(mount.get("RW", True))
            volumes.append(
                VolumeMountInfo(name=vol_name, target_path=target_path, read_only=not rw)
            )

    networks: list[ContainerNetworkAttachment] = []
    raw_networks = net_settings.get("Networks")
    if isinstance(raw_networks, Mapping):
        for net_name, net_data in raw_networks.items():
            if not isinstance(net_data, Mapping):
                continue
            ip_val = str(net_data.get("IPAddress") or "").strip() or None
            raw_aliases = net_data.get("Aliases")
            aliases = tuple(str(a) for a in raw_aliases) if isinstance(raw_aliases, list) else ()
            networks.append(
                ContainerNetworkAttachment(
                    network_name=str(net_name),
                    ip_address=ip_val,
                    aliases=aliases,
                )
            )

    created_at = parse_timestamp(raw.get("Created")) or datetime.fromtimestamp(0, tz=UTC)
    return ContainerDetails(
        id=full_id,
        short_id=full_id[:12],
        name=name,
        image=str(raw.get("ImageName") or config_obj.get("Image") or ""),
        image_id=str(raw.get("Image") or ""),
        state=state,
        running=running,
        exit_code=exit_code,
        created_at=created_at,
        started_at=parse_timestamp(state_obj.get("StartedAt")),
        finished_at=parse_timestamp(state_obj.get("FinishedAt")),
        command=command,
        ports=_parse_inspect_ports(net_settings.get("Ports")),
        env=_parse_env_list(config_obj.get("Env")),
        volumes=tuple(volumes),
        networks=tuple(networks),
        labels=labels,
        restart_count=int(raw.get("RestartCount") or 0),
        rootless=True,
    )


def build_container_create_payload(spec: ContainerCreateSpec) -> dict[str, Any]:
    """Build a Podman Libpod v5 SpecGenerator JSON payload for detached rootless creation."""
    payload: dict[str, Any] = {
        "name": spec.name.value,
        "image": spec.image.value,
        "terminal": False,
        "stdin": False,
    }
    if spec.command is not None:
        payload["command"] = list(spec.command.args)
    if spec.env:
        payload["env"] = dict(spec.env)
    if spec.ports:
        payload["portmappings"] = [
            {
                "host_ip": pm.host_ip,
                "host_port": pm.host_port,
                "container_port": pm.container_port,
                "protocol": pm.protocol,
            }
            for pm in spec.ports
        ]
    if spec.volumes:
        payload["volumes"] = [
            {
                "Name": vm.volume_name.value,
                "Dest": vm.target_path.value,
                "Options": ["ro"] if vm.read_only else ["rw"],
            }
            for vm in spec.volumes
        ]
    if spec.network is not None:
        payload["networks"] = {spec.network.value: {}}
    return payload


def _short_image_id(image_id: str) -> str:
    clean = image_id.removeprefix("sha256:")
    return clean[:12]


def map_image_summary(raw: Mapping[str, Any]) -> ImageSummary:
    full_id = str(raw.get("Id") or "")
    raw_tags = raw.get("RepoTags") or raw.get("Names") or []
    repo_tags = (
        tuple(str(t) for t in raw_tags if t and str(t) != "<none>:<none>")
        if isinstance(raw_tags, list)
        else ()
    )
    created_at = parse_timestamp(raw.get("Created")) or datetime.fromtimestamp(0, tz=UTC)
    return ImageSummary(
        id=full_id,
        short_id=_short_image_id(full_id),
        repo_tags=repo_tags,
        size_bytes=int(raw.get("Size") or 0),
        created_at=created_at,
    )


def map_image_details(raw: Mapping[str, Any]) -> ImageDetails:
    full_id = str(raw.get("Id") or "")
    raw_tags = raw.get("RepoTags") or []
    repo_tags = tuple(str(t) for t in raw_tags) if isinstance(raw_tags, list) else ()
    raw_digests = raw.get("RepoDigests") or []
    repo_digests = tuple(str(d) for d in raw_digests) if isinstance(raw_digests, list) else ()

    raw_config = raw.get("Config")
    config_obj: Mapping[str, Any] = raw_config if isinstance(raw_config, Mapping) else {}

    raw_ep = config_obj.get("Entrypoint")
    entrypoint = tuple(str(x) for x in raw_ep) if isinstance(raw_ep, list) else ()

    raw_cmd = config_obj.get("Cmd")
    cmd = tuple(str(x) for x in raw_cmd) if isinstance(raw_cmd, list) else ()

    raw_exposed = config_obj.get("ExposedPorts")
    exposed_ports = tuple(str(k) for k in raw_exposed) if isinstance(raw_exposed, Mapping) else ()

    raw_labels = config_obj.get("Labels")
    labels = (
        {str(k): str(v) for k, v in raw_labels.items()} if isinstance(raw_labels, Mapping) else {}
    )
    created_at = parse_timestamp(raw.get("Created")) or datetime.fromtimestamp(0, tz=UTC)
    return ImageDetails(
        id=full_id,
        short_id=_short_image_id(full_id),
        repo_tags=repo_tags,
        repo_digests=repo_digests,
        size_bytes=int(raw.get("Size") or 0),
        created_at=created_at,
        architecture=str(raw.get("Architecture") or ""),
        os=str(raw.get("Os") or ""),
        entrypoint=entrypoint,
        cmd=cmd,
        exposed_ports=exposed_ports,
        env=_parse_env_list(config_obj.get("Env")),
        labels=labels,
    )


def map_volume_summary(raw: Mapping[str, Any]) -> VolumeSummary:
    # Intentionally omit raw host Mountpoint (FR-003)
    return VolumeSummary(
        name=str(raw.get("Name") or ""),
        driver=str(raw.get("Driver") or "local"),
        scope=str(raw.get("Scope") or "local"),
        anonymous=bool(raw.get("Anonymous", False)),
        created_at=parse_timestamp(raw.get("CreatedAt")),
    )


def map_volume_details(raw: Mapping[str, Any]) -> VolumeDetails:
    # Intentionally omit raw host Mountpoint (FR-003)
    raw_labels = raw.get("Labels")
    labels = (
        {str(k): str(v) for k, v in raw_labels.items()} if isinstance(raw_labels, Mapping) else {}
    )
    raw_options = raw.get("Options")
    options = (
        {str(k): str(v) for k, v in raw_options.items()} if isinstance(raw_options, Mapping) else {}
    )
    return VolumeDetails(
        name=str(raw.get("Name") or ""),
        driver=str(raw.get("Driver") or "local"),
        scope=str(raw.get("Scope") or "local"),
        anonymous=bool(raw.get("Anonymous", False)),
        labels=labels,
        options=options,
        created_at=parse_timestamp(raw.get("CreatedAt")),
    )


def _parse_subnets(raw_subnets: Any) -> tuple[NetworkSubnet, ...]:
    if not isinstance(raw_subnets, list):
        return ()
    parsed: list[NetworkSubnet] = []
    for entry in raw_subnets:
        if not isinstance(entry, Mapping):
            continue
        subnet = str(entry.get("subnet") or "").strip()
        if not subnet:
            continue
        gateway = str(entry.get("gateway") or "").strip() or None
        parsed.append(NetworkSubnet(subnet=subnet, gateway=gateway))
    return tuple(parsed)


def map_network_summary(raw: Mapping[str, Any]) -> NetworkSummary:
    return NetworkSummary(
        id=str(raw.get("id") or raw.get("Id") or ""),
        name=str(raw.get("name") or raw.get("Name") or ""),
        driver=str(raw.get("driver") or raw.get("Driver") or "bridge"),
        subnets=_parse_subnets(raw.get("subnets")),
        internal=bool(raw.get("internal", False)),
        dns_enabled=bool(raw.get("dns_enabled", False)),
        created_at=parse_timestamp(raw.get("created") or raw.get("Created")),
    )


def map_network_details(raw: Mapping[str, Any]) -> NetworkDetails:
    raw_labels = raw.get("labels") or raw.get("Labels")
    labels = (
        {str(k): str(v) for k, v in raw_labels.items()} if isinstance(raw_labels, Mapping) else {}
    )
    raw_options = raw.get("options") or raw.get("Options")
    options = (
        {str(k): str(v) for k, v in raw_options.items()} if isinstance(raw_options, Mapping) else {}
    )
    return NetworkDetails(
        id=str(raw.get("id") or raw.get("Id") or ""),
        name=str(raw.get("name") or raw.get("Name") or ""),
        driver=str(raw.get("driver") or raw.get("Driver") or "bridge"),
        subnets=_parse_subnets(raw.get("subnets")),
        internal=bool(raw.get("internal", False)),
        dns_enabled=bool(raw.get("dns_enabled", False)),
        created_at=parse_timestamp(raw.get("created") or raw.get("Created")),
        labels=labels,
        options=options,
        ipv6_enabled=bool(raw.get("ipv6_enabled", False)),
    )
