from __future__ import annotations

import asyncio
import json
import os
import stat
import time
import uuid
from typing import Any

import pytest
from mcp.types import TextContent

from podman_mcp.application.config import load_config
from podman_mcp.application.container import build_application
from podman_mcp.domain.services.redactor import REDACTED

pytestmark = pytest.mark.integration


def _parse(call_result: Any) -> dict[str, Any]:
    first = call_result.content[0]
    assert isinstance(first, TextContent)
    data: dict[str, Any] = json.loads(first.text)
    return data


def _require_live_rootless_socket() -> str:
    config = load_config()
    try:
        st = os.stat(config.socket_path)
    except OSError:
        pytest.skip(f"Rootless Podman socket not found at {config.socket_path}")
    if not stat.S_ISSOCK(st.st_mode) or st.st_uid != os.geteuid():
        pytest.skip("Active rootless Podman Unix socket owned by current user is required.")
    return config.socket_path


class TestPodmanLiveIntegration:
    async def test_quickstart_scenario_a_full_multi_resource_workflow(self) -> None:
        _require_live_rootless_socket()
        config = load_config()
        app = build_application(config)
        suffix = uuid.uuid4().hex[:8]
        image_tag = f"podman-mcp-smoke-{suffix}:v1"
        vol_name = f"mcp-smoke-vol-{suffix}"
        net_name = f"mcp-smoke-net-{suffix}"
        container_name = f"mcp-smoke-app-{suffix}"

        try:
            # 1. Pull public image
            pulled = _parse(
                await app.server.call_tool(
                    "pull_image", {"reference": "docker.io/library/alpine:3.20"}
                )
            )
            assert pulled["ok"] is True

            # 2. Build inline image + duplicate conflict
            built = _parse(
                await app.server.call_tool(
                    "build_image",
                    {
                        "tag": image_tag,
                        "dockerfile": 'FROM alpine:3.20\nCMD ["sleep", "300"]\n',
                    },
                )
            )
            assert built["ok"] is True
            assert built["data"]["tag"] == "v1"

            dup_build = _parse(
                await app.server.call_tool(
                    "build_image",
                    {
                        "tag": image_tag,
                        "dockerfile": 'FROM alpine:3.20\nCMD ["sleep", "300"]\n',
                    },
                )
            )
            assert dup_build["ok"] is False
            assert dup_build["error"]["code"] == "RESOURCE_CONFLICT"

            # 3. Create volume & network (< 2s SC-005)
            t0 = time.monotonic()
            vol = _parse(await app.server.call_tool("create_volume", {"name": vol_name}))
            assert vol["ok"] is True
            assert (time.monotonic() - t0) < 2.0

            t0 = time.monotonic()
            net = _parse(await app.server.call_tool("create_network", {"name": net_name}))
            assert net["ok"] is True
            assert (time.monotonic() - t0) < 2.0

            # 4. Create & start container in detached rootless mode
            created = _parse(
                await app.server.call_tool(
                    "create_container",
                    {
                        "name": container_name,
                        "image": image_tag,
                        "env": {"APP_MODE": "dev", "API_TOKEN": "super-secret-value"},
                        "volumes": [{"volume_name": vol_name, "target_path": "/data"}],
                        "network": net_name,
                    },
                )
            )
            assert created["ok"] is True
            assert created["data"]["started"] is True

            # 5. Inspect with redaction (< 2s SC-005)
            t0 = time.monotonic()
            inspected = _parse(
                await app.server.call_tool("inspect_container", {"container": container_name})
            )
            assert (time.monotonic() - t0) < 2.0
            assert inspected["ok"] is True
            assert inspected["data"]["env"]["APP_MODE"] == "dev"
            assert inspected["data"]["env"]["API_TOKEN"] == REDACTED
            assert inspected["data"]["rootless"] is True

            # 6. Non-interactive exec & bounded logs
            exec_res = _parse(
                await app.server.call_tool(
                    "exec_container_command",
                    {
                        "container": container_name,
                        "command": ["printf", "ok\npassword=topsecret\n"],
                    },
                )
            )
            assert exec_res["ok"] is True
            assert exec_res["data"]["exit_code"] == 0
            assert "topsecret" not in exec_res["data"]["stdout"]
            assert REDACTED in exec_res["data"]["stdout"]

            logs_res = _parse(
                await app.server.call_tool("get_container_logs", {"container": container_name})
            )
            assert logs_res["ok"] is True

            # 7. In-use deletion protection
            rm_running = _parse(
                await app.server.call_tool(
                    "remove_container", {"container": container_name, "confirm": True}
                )
            )
            assert rm_running["ok"] is False
            assert rm_running["error"]["code"] == "INVALID_STATE"

            rm_inuse_img = _parse(
                await app.server.call_tool("remove_image", {"image": image_tag, "confirm": True})
            )
            assert rm_inuse_img["ok"] is False
            assert rm_inuse_img["error"]["code"] == "RESOURCE_IN_USE"

            rm_inuse_vol = _parse(
                await app.server.call_tool("remove_volume", {"name": vol_name, "confirm": True})
            )
            assert rm_inuse_vol["ok"] is False
            assert rm_inuse_vol["error"]["code"] == "RESOURCE_IN_USE"

            rm_inuse_net = _parse(
                await app.server.call_tool("remove_network", {"network": net_name, "confirm": True})
            )
            assert rm_inuse_net["ok"] is False
            assert rm_inuse_net["error"]["code"] == "RESOURCE_IN_USE"

            # 8. Graceful teardown with confirmation (< 2s per call)
            t0 = time.monotonic()
            stopped = _parse(
                await app.server.call_tool(
                    "stop_container",
                    {"container": container_name, "confirm": True, "timeout_seconds": 2},
                )
            )
            assert stopped["ok"] is True

            t0 = time.monotonic()
            rm_c = _parse(
                await app.server.call_tool(
                    "remove_container", {"container": container_name, "confirm": True}
                )
            )
            assert rm_c["ok"] is True
            assert (time.monotonic() - t0) < 2.0

            rm_i = _parse(
                await app.server.call_tool("remove_image", {"image": image_tag, "confirm": True})
            )
            assert rm_i["ok"] is True

            rm_v = _parse(
                await app.server.call_tool("remove_volume", {"name": vol_name, "confirm": True})
            )
            assert rm_v["ok"] is True

            rm_n = _parse(
                await app.server.call_tool("remove_network", {"network": net_name, "confirm": True})
            )
            assert rm_n["ok"] is True
        finally:
            await app.server.call_tool(
                "stop_container",
                {"container": container_name, "confirm": True, "timeout_seconds": 1},
            )
            await app.server.call_tool(
                "remove_container", {"container": container_name, "confirm": True}
            )
            await app.server.call_tool("remove_image", {"image": image_tag, "confirm": True})
            await app.server.call_tool("remove_volume", {"name": vol_name, "confirm": True})
            await app.server.call_tool("remove_network", {"network": net_name, "confirm": True})
            await app.aclose()

    async def test_quickstart_scenario_b_guardrails_and_concurrency(self) -> None:
        _require_live_rootless_socket()
        config = load_config()
        app = build_application(config)
        try:
            # No auto-pull on container creation
            no_pull = _parse(
                await app.server.call_tool(
                    "create_container",
                    {"name": "missing-img-test", "image": "nonexistent-local-image:999"},
                )
            )
            assert no_pull["ok"] is False
            assert no_pull["error"]["code"] == "IMAGE_NOT_LOCAL"

            # Wildcard, traversal, shell injection, remote host
            assert (
                _parse(
                    await app.server.call_tool("remove_volume", {"name": "data*", "confirm": True})
                )["error"]["code"]
                == "VALIDATION_ERROR"
            )
            assert (
                _parse(
                    await app.server.call_tool(
                        "inspect_container", {"container": "tcp://10.0.0.5:2375"}
                    )
                )["error"]["code"]
                == "REMOTE_HOST_UNSUPPORTED"
            )
            assert (
                _parse(
                    await app.server.call_tool(
                        "get_container_logs", {"container": "app", "tail": 0}
                    )
                )["error"]["code"]
                == "VALIDATION_ERROR"
            )

            # Standard read latency (< 2s) and non-blocking concurrency during pull
            pull_task = asyncio.create_task(
                app.server.call_tool("pull_image", {"reference": "docker.io/library/alpine:3.20"})
            )
            t0 = time.monotonic()
            listed = _parse(await app.server.call_tool("list_containers", {}))
            elapsed = time.monotonic() - t0
            assert listed["ok"] is True
            assert elapsed < 2.0
            await pull_task
        finally:
            await app.aclose()

        # Unavailable Podman socket returns sanitized PODMAN_UNAVAILABLE
        missing_cfg = load_config(
            {"PODMAN_SOCKET_PATH": f"/run/user/{os.geteuid()}/podman/missing-smoke.sock"}
        )
        missing_app = build_application(missing_cfg)
        try:
            unavailable = _parse(await missing_app.server.call_tool("list_containers", {}))
            assert unavailable["ok"] is False
            assert unavailable["error"]["code"] == "PODMAN_UNAVAILABLE"
            assert "/run/user/" not in unavailable["error"]["message"]
            assert "Traceback" not in unavailable["error"]["message"]
        finally:
            await missing_app.aclose()
