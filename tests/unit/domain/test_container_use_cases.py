from __future__ import annotations

from datetime import UTC, datetime

import pytest

from podman_mcp.domain.entities.container import (
    ContainerDetails,
    ContainerState,
)
from podman_mcp.domain.exceptions import (
    ConfirmationRequiredError,
    ImageNotLocalError,
    InvalidResourceStateError,
    OperationTimeoutError,
    PodmanRuntimeError,
    PodmanUnavailableError,
    ResourceConflictError,
    ResourceNotFoundError,
    ValidationError,
)
from podman_mcp.domain.services.pagination import PaginationService
from podman_mcp.domain.services.redactor import REDACTED, SecretRedactor
from podman_mcp.domain.use_cases.containers.create_container import CreateContainerUseCase
from podman_mcp.domain.use_cases.containers.exec_command import ExecContainerCommandUseCase
from podman_mcp.domain.use_cases.containers.get_logs import GetContainerLogsUseCase
from podman_mcp.domain.use_cases.containers.inspect_container import InspectContainerUseCase
from podman_mcp.domain.use_cases.containers.lifecycle import (
    RemoveContainerUseCase,
    RestartContainerUseCase,
    StartContainerUseCase,
    StopContainerUseCase,
)
from podman_mcp.domain.use_cases.containers.list_containers import ListContainersUseCase
from podman_mcp.domain.value_objects.container_config import (
    ContainerPath,
    PortMapping,
    VolumeMount,
)
from podman_mcp.domain.value_objects.identifiers import VolumeName
from tests.fakes.container_fake import FakeContainerPort


def _sample_container(
    name: str = "app",
    state: ContainerState = ContainerState.RUNNING,
) -> ContainerDetails:
    return ContainerDetails(
        id="a" * 64,
        short_id="a" * 12,
        name=name,
        image="postgres:15",
        image_id="sha256:" + "b" * 64,
        state=state,
        running=state is ContainerState.RUNNING,
        exit_code=0 if state is ContainerState.STOPPED else None,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        finished_at=None,
        command=("postgres", "--password=topsecret"),
        ports=(),
        env={"APP_ENV": "dev", "POSTGRES_PASSWORD": "secret-password"},
        volumes=(),
        networks=(),
        labels={"team": "core", "api_token": "ghp_1234567890abcdefghijklmnop"},
        restart_count=0,
        rootless=True,
    )


class TestListContainersUseCase:
    async def test_lists_and_paginates_containers(self) -> None:
        port = FakeContainerPort(
            containers=[
                _sample_container("web", ContainerState.RUNNING),
                _sample_container("db", ContainerState.STOPPED),
            ]
        )
        uc = ListContainersUseCase(port, PaginationService(default_page_limit=1, max_page_limit=10))
        page = await uc.execute(all_containers=True, limit=1, offset=0)
        assert page.total == 2
        assert page.returned == 1
        assert page.has_more is True
        assert page.next_offset == 1

    async def test_rejects_invalid_limit(self) -> None:
        port = FakeContainerPort()
        uc = ListContainersUseCase(port, PaginationService())
        with pytest.raises(ValidationError):
            await uc.execute(limit=0)

    async def test_propagates_unavailable_error(self) -> None:
        port = FakeContainerPort(error=PodmanUnavailableError("down"))
        uc = ListContainersUseCase(port, PaginationService())
        with pytest.raises(PodmanUnavailableError):
            await uc.execute()


class TestCreateContainerUseCase:
    async def test_creates_and_starts_container_in_detached_mode(self) -> None:
        port = FakeContainerPort(local_images={"postgres:15"})
        uc = CreateContainerUseCase(port)
        created = await uc.execute(
            name="app",
            image="postgres:15",
            command=["echo", "Hello, world!"],
            ports=[PortMapping.create(container_port=5432, host_port=5432)],
            env={"APP_ENV": "dev"},
            volumes=[
                VolumeMount(
                    volume_name=VolumeName("pg_data"),
                    target_path=ContainerPath("/var/lib/postgresql/data"),
                )
            ],
            network="dev-net",
            start=True,
        )
        assert created.name == "app"
        assert created.state is ContainerState.RUNNING
        assert created.running is True

    async def test_creates_without_starting_when_start_false(self) -> None:
        port = FakeContainerPort(local_images={"alpine:3.20"})
        uc = CreateContainerUseCase(port)
        created = await uc.execute(name="idle", image="alpine:3.20", start=False)
        assert created.state is ContainerState.CREATED
        assert created.running is False

    async def test_rejects_missing_local_image_without_auto_pull(self) -> None:
        port = FakeContainerPort(local_images=set())
        uc = CreateContainerUseCase(port)
        with pytest.raises(ImageNotLocalError):
            await uc.execute(name="app", image="postgres:15")

    async def test_rejects_duplicate_container_name(self) -> None:
        port = FakeContainerPort(
            local_images={"postgres:15"},
            containers=[_sample_container("app")],
        )
        uc = CreateContainerUseCase(port)
        with pytest.raises(ResourceConflictError):
            await uc.execute(name="app", image="postgres:15")

    async def test_rolls_back_created_container_if_auto_start_fails(self) -> None:
        port = FakeContainerPort(
            local_images={"postgres:15"},
            start_error=PodmanRuntimeError("port already in use"),
        )
        uc = CreateContainerUseCase(port)
        with pytest.raises(PodmanRuntimeError):
            await uc.execute(name="app", image="postgres:15", start=True)
        assert "app" not in port.containers

    async def test_reports_rollback_failure_in_hint_if_cleanup_also_fails(self) -> None:
        port = FakeContainerPort(
            local_images={"postgres:15"},
            start_error=PodmanRuntimeError("start failed"),
            remove_error=PodmanRuntimeError("cleanup failed"),
        )
        uc = CreateContainerUseCase(port)
        with pytest.raises(PodmanRuntimeError) as exc_info:
            await uc.execute(name="app", image="postgres:15", start=True)
        assert exc_info.value.hint is not None
        assert "cleanup" in exc_info.value.hint.lower()

    async def test_rejects_invalid_env_key_and_propagates_timeout(self) -> None:
        port = FakeContainerPort(local_images={"postgres:15"})
        uc = CreateContainerUseCase(port)
        with pytest.raises(ValidationError):
            await uc.execute(name="app", image="postgres:15", env={"1BAD": "x"})

        port.set_error(OperationTimeoutError("timed out"))
        with pytest.raises(OperationTimeoutError):
            await uc.execute(name="app", image="postgres:15")


class TestInspectContainerUseCase:
    async def test_inspects_and_redacts_secrets(self) -> None:
        port = FakeContainerPort(containers=[_sample_container("app")])
        uc = InspectContainerUseCase(port, SecretRedactor())
        details = await uc.execute("app")

        assert details.env["APP_ENV"] == "dev"
        assert details.env["POSTGRES_PASSWORD"] == REDACTED
        assert details.labels["team"] == "core"
        assert details.labels["api_token"] == REDACTED
        assert "topsecret" not in " ".join(details.command)

    async def test_rejects_missing_and_wildcard_and_infra_errors(self) -> None:
        port = FakeContainerPort()
        uc = InspectContainerUseCase(port, SecretRedactor())
        with pytest.raises(ValidationError):
            await uc.execute("app*")
        with pytest.raises(ResourceNotFoundError):
            await uc.execute("missing")
        port.set_error(PodmanUnavailableError("down"))
        with pytest.raises(PodmanUnavailableError):
            await uc.execute("app")


class TestLifecycleUseCases:
    async def test_start_stop_restart_and_remove_happy_path(self) -> None:
        port = FakeContainerPort(containers=[_sample_container("app", ContainerState.STOPPED)])

        started = await StartContainerUseCase(port).execute("app")
        assert started.state is ContainerState.RUNNING

        restarted = await RestartContainerUseCase(port).execute("app", timeout_seconds=5)
        assert restarted.state is ContainerState.RUNNING
        assert port.last_timeout_seconds == 5

        stopped = await StopContainerUseCase(port).execute("app", confirm=True, timeout_seconds=8)
        assert stopped.state is ContainerState.STOPPED
        assert port.last_timeout_seconds == 8

        removed = await RemoveContainerUseCase(port).execute("app", confirm=True)
        assert removed.name == "app"
        assert "app" not in port.containers

    async def test_confirmation_and_state_guardrails(self) -> None:
        port = FakeContainerPort(containers=[_sample_container("app", ContainerState.RUNNING)])

        with pytest.raises(InvalidResourceStateError):
            await StartContainerUseCase(port).execute("app")

        with pytest.raises(ConfirmationRequiredError):
            await StopContainerUseCase(port).execute("app", confirm=False)

        with pytest.raises(ValidationError):
            await StopContainerUseCase(port).execute("app", confirm=True, timeout_seconds=0)

        with pytest.raises(ValidationError):
            await RestartContainerUseCase(port).execute("app", timeout_seconds=61)

        with pytest.raises(ConfirmationRequiredError):
            await RemoveContainerUseCase(port).execute("app", confirm=False)

        with pytest.raises(InvalidResourceStateError):
            await RemoveContainerUseCase(port).execute("app", confirm=True)

        await StopContainerUseCase(port).execute("app", confirm=True)
        with pytest.raises(InvalidResourceStateError):
            await StopContainerUseCase(port).execute("app", confirm=True)

    async def test_propagates_timeout_on_lifecycle_ops(self) -> None:
        port = FakeContainerPort(error=OperationTimeoutError("timeout"))
        with pytest.raises(OperationTimeoutError):
            await StartContainerUseCase(port).execute("app")
        with pytest.raises(OperationTimeoutError):
            await StopContainerUseCase(port).execute("app", confirm=True)
        with pytest.raises(OperationTimeoutError):
            await RestartContainerUseCase(port).execute("app")
        with pytest.raises(OperationTimeoutError):
            await RemoveContainerUseCase(port).execute("app", confirm=True)


class TestGetContainerLogsUseCase:
    async def test_fetches_default_100_lines_and_redacts_secrets(self) -> None:
        lines = [f"line-{i} password=secret{i}" for i in range(150)]
        port = FakeContainerPort(
            containers=[_sample_container("app", ContainerState.EXITED)],
            logs_by_container={"app": lines},
        )
        uc = GetContainerLogsUseCase(port, SecretRedactor())
        result = await uc.execute("app")

        assert result.returned_lines == 100
        assert all("secret" not in line for line in result.lines)
        assert any(REDACTED in line for line in result.lines)

    async def test_rejects_invalid_tail_and_both_streams_disabled(self) -> None:
        port = FakeContainerPort(containers=[_sample_container("app")])
        uc = GetContainerLogsUseCase(port, SecretRedactor(), max_log_lines=500)

        with pytest.raises(ValidationError):
            await uc.execute("app", tail=0)
        with pytest.raises(ValidationError):
            await uc.execute("app", tail=-5)
        with pytest.raises(ValidationError):
            await uc.execute("app", tail=501)
        with pytest.raises(ValidationError):
            await uc.execute("app", stdout=False, stderr=False)

    async def test_truncates_logs_exceeding_byte_cap(self) -> None:
        port = FakeContainerPort(
            containers=[_sample_container("app")],
            logs_by_container={"app": ["x" * 100, "y" * 100]},
        )
        uc = GetContainerLogsUseCase(port, SecretRedactor(), max_log_bytes=120)
        result = await uc.execute("app", tail=10)
        assert result.truncated is True
        assert result.truncation_reason is not None
        assert result.returned_bytes <= 120

    async def test_propagates_infra_error_on_logs(self) -> None:
        port = FakeContainerPort(error=PodmanUnavailableError("down"))
        uc = GetContainerLogsUseCase(port, SecretRedactor())
        with pytest.raises(PodmanUnavailableError):
            await uc.execute("app")


class TestExecContainerCommandUseCase:
    async def test_executes_command_and_redacts_output(self) -> None:
        port = FakeContainerPort(
            containers=[_sample_container("app", ContainerState.RUNNING)],
            exec_response=(0, "hello token=ghp_abcdefghijklmnopqrstuvwxyz123456\n", "err\n"),
        )
        uc = ExecContainerCommandUseCase(
            port, SecretRedactor(), exec_timeout_seconds=30.0, max_exec_timeout_seconds=120.0
        )
        result = await uc.execute(
            "app",
            command=["echo", "hello"],
            env={"APP_ENV": "dev"},
            workdir="/app",
            timeout_seconds=45,
        )
        assert result.exit_code == 0
        assert "ghp_" not in result.stdout
        assert REDACTED in result.stdout
        assert port.last_exec_timeout_seconds == 45.0

    async def test_rejects_stopped_container_and_invalid_timeout(self) -> None:
        port = FakeContainerPort(
            containers=[_sample_container("app", ContainerState.STOPPED)],
        )
        uc = ExecContainerCommandUseCase(port, SecretRedactor(), max_exec_timeout_seconds=60.0)
        with pytest.raises(InvalidResourceStateError):
            await uc.execute("app", command=["echo", "hi"])
        with pytest.raises(ValidationError):
            await uc.execute("app", command=["echo", "hi"], timeout_seconds=61)
        with pytest.raises(ValidationError):
            await uc.execute("app", command=[])

    async def test_propagates_timeout_and_truncates_output(self) -> None:
        port = FakeContainerPort(
            containers=[_sample_container("app", ContainerState.RUNNING)],
            exec_response=(1, "a" * 200, "b" * 200),
        )
        uc = ExecContainerCommandUseCase(port, SecretRedactor(), max_exec_output_bytes=100)
        result = await uc.execute("app", command=["sh", "-c", "exit 1"])
        assert result.exit_code == 1
        assert result.truncated is True

        port.set_error(OperationTimeoutError("timed out"))
        with pytest.raises(OperationTimeoutError):
            await uc.execute("app", command=["sleep", "99"])
