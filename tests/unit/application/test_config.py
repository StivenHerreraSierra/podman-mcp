from __future__ import annotations

import pytest

from podman_mcp.application.config import load_config
from podman_mcp.domain.exceptions import (
    RemoteHostUnsupportedError,
    RootlessRequiredError,
    ValidationError,
)


class TestConfigLoader:
    def test_loads_defaults_with_xdg_runtime_dir(self) -> None:
        cfg = load_config({"XDG_RUNTIME_DIR": "/run/user/1000"}, euid=1000)
        assert cfg.socket_path == "/run/user/1000/podman/podman.sock"
        assert cfg.api_version == "v5.0.0"
        assert cfg.default_timeout_seconds == 15.0
        assert cfg.exec_timeout_seconds == 30.0
        assert cfg.max_exec_timeout_seconds == 120.0
        assert cfg.pull_timeout_seconds == 300.0
        assert cfg.build_timeout_seconds == 300.0
        assert cfg.default_page_limit == 20
        assert cfg.max_page_limit == 100
        assert cfg.default_log_lines == 100
        assert cfg.max_log_lines == 1000
        assert cfg.max_log_bytes == 65_536
        assert cfg.max_exec_output_bytes == 65_536
        assert cfg.max_dockerfile_bytes == 262_144
        assert cfg.log_level == "INFO"

    def test_falls_back_to_local_unix_container_host_and_uid_path(self) -> None:
        cfg = load_config(
            {"CONTAINER_HOST": "unix:///run/user/1000/podman/custom.sock"},
            euid=1000,
        )
        assert cfg.socket_path == "/run/user/1000/podman/custom.sock"

        cfg_uid = load_config({}, euid=1042)
        assert cfg_uid.socket_path == "/run/user/1042/podman/podman.sock"

    def test_podman_socket_path_takes_precedence_over_container_host(self) -> None:
        cfg = load_config(
            {
                "PODMAN_SOCKET_PATH": "/run/user/1000/podman/preferred.sock",
                "CONTAINER_HOST": "unix:///run/user/1000/podman/other.sock",
            },
            euid=1000,
        )
        assert cfg.socket_path == "/run/user/1000/podman/preferred.sock"

    @pytest.mark.parametrize(
        "env_var",
        [
            {"PODMAN_SOCKET_PATH": "ssh://user@remote/run/podman.sock"},
            {"PODMAN_SOCKET_PATH": "tcp://10.0.0.5:2375"},
            {"PODMAN_SOCKET_PATH": "http://127.0.0.1:8080"},
            {"CONTAINER_HOST": "ssh://user@remote/run/podman.sock"},
            {"CONTAINER_HOST": "podman+ssh://host/run/podman.sock"},
            {"CONTAINER_HOST": "tcp://remote:2375"},
        ],
    )
    def test_rejects_remote_uris(self, env_var: dict[str, str]) -> None:
        with pytest.raises(RemoteHostUnsupportedError):
            load_config(env_var, euid=1000)

    def test_rejects_root_uid(self) -> None:
        with pytest.raises(RootlessRequiredError):
            load_config({"XDG_RUNTIME_DIR": "/run/user/0"}, euid=0)

    @pytest.mark.parametrize(
        "rootful_path",
        [
            "/run/podman/podman.sock",
            "/var/run/podman/podman.sock",
            "/var/run/docker.sock",
            "unix:///run/podman/podman.sock",
        ],
    )
    def test_rejects_known_rootful_sockets(self, rootful_path: str) -> None:
        with pytest.raises(RootlessRequiredError):
            load_config({"PODMAN_SOCKET_PATH": rootful_path}, euid=1000)

    @pytest.mark.parametrize(
        "bad_env",
        [
            {"PODMAN_DEFAULT_TIMEOUT_SECONDS": "0"},
            {"PODMAN_EXEC_TIMEOUT_SECONDS": "60", "PODMAN_MAX_EXEC_TIMEOUT_SECONDS": "30"},
            {"PODMAN_DEFAULT_PAGE_LIMIT": "200", "PODMAN_MAX_PAGE_LIMIT": "100"},
            {"PODMAN_DEFAULT_LOG_LINES": "2000", "PODMAN_MAX_LOG_LINES": "1000"},
            {"PODMAN_MAX_LOG_BYTES": "0"},
            {"PODMAN_MAX_DOCKERFILE_BYTES": "-5"},
            {"PODMAN_MCP_LOG_LEVEL": "INVALID_LEVEL"},
            {"PODMAN_DEFAULT_TIMEOUT_SECONDS": "not-a-number"},
        ],
    )
    def test_rejects_invalid_bounds_and_values(self, bad_env: dict[str, str]) -> None:
        with pytest.raises(ValidationError):
            load_config(bad_env, euid=1000)
