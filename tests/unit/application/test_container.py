from __future__ import annotations

import json

import pytest

from podman_mcp.application.config import load_config
from podman_mcp.application.container import build_application
from podman_mcp.application.main import main


class TestApplicationContainerAndMain:
    async def test_wires_di_container_and_registers_us1_tools(self) -> None:
        config = load_config({"XDG_RUNTIME_DIR": "/run/user/1000"}, euid=1000)
        app = build_application(config)
        try:
            tools = await app.server.list_tools()
            names = {tool.name for tool in tools}
            assert len(names) == 22
            expected_us1 = {
                "list_containers",
                "create_container",
                "inspect_container",
                "start_container",
                "stop_container",
                "restart_container",
                "remove_container",
            }
            assert expected_us1.issubset(names)
        finally:
            await app.aclose()

    def test_main_fails_fast_on_remote_socket_with_stderr_json_and_zero_stdout(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setenv("PODMAN_SOCKET_PATH", "ssh://user@remote/run/podman.sock")
        exit_code = main()
        captured = capsys.readouterr()

        assert exit_code != 0
        assert captured.out == ""
        payload = json.loads(captured.err.strip().splitlines()[-1])
        assert payload["error_code"] == "REMOTE_HOST_UNSUPPORTED"
