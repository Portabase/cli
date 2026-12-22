import json
import subprocess

import pytest

from core.errors import DockerError
from services import docker
from services.docker import DockerRunner


def project_name_is_the_slugified_folder(tmp_path):
    folder = tmp_path / "My Agent"
    folder.mkdir()
    assert DockerRunner.project_name(folder) == "my-agent"


def binary_missing(monkeypatch):
    monkeypatch.setattr(docker.shutil, "which", lambda _: None)
    runner = DockerRunner()
    assert not runner.available()
    with pytest.raises(DockerError, match="Docker not found"):
        _ = runner.binary


def binary_explicit():
    assert DockerRunner("/opt/docker").binary == "/opt/docker"


AGENT_IMAGE = "portabase/agent:latest"


def _runner_with(monkeypatch, *containers):
    calls = []

    def run(cmd, **_):
        calls.append(cmd[1:])
        stdout = {
            "ps": "\n".join(container["Id"] for container in containers),
            "inspect": json.dumps(containers),
        }.get(cmd[1], "")
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")

    monkeypatch.setattr(docker.subprocess, "run", run)
    return DockerRunner("docker"), calls


def _container(folder, image=AGENT_IMAGE, hosts=None):
    return {
        "Id": "c1",
        "Name": "/edge-app",
        "Config": {
            "Image": image,
            "Labels": {"com.docker.compose.project.working_dir": str(folder)},
        },
        "HostConfig": {"ExtraHosts": hosts},
    }


@pytest.mark.parametrize(
    ("hosts", "host_gateway"), [(["localhost:host-gateway"], True), (None, False)]
)
def former_agent_is_recognised(tmp_path, monkeypatch, hosts, host_gateway):
    runner, calls = _runner_with(monkeypatch, _container(tmp_path, hosts=hosts))
    former = runner.former_agent(tmp_path)
    assert (former.id, former.name) == ("c1", "edge-app")
    assert former.host_gateway is host_gateway
    runner.remove_container(former.id)
    assert calls[-2:] == [["stop", "c1"], ["rm", "c1"]]


def former_agent_ignores_the_containers_of_others(tmp_path, monkeypatch):
    others = [
        _container(tmp_path, image="portabase/portabase:latest"),
        _container(tmp_path, image="company/app:latest"),
        _container(tmp_path / "another"),
    ]
    runner, _ = _runner_with(monkeypatch, *others)
    assert runner.former_agent(tmp_path) is None


def former_agent_without_any_container(tmp_path, monkeypatch):
    runner, calls = _runner_with(monkeypatch)
    assert runner.former_agent(tmp_path) is None
    assert [call[0] for call in calls] == ["ps"]


def a_failing_docker_command_is_an_error(tmp_path, monkeypatch):
    failed = subprocess.CompletedProcess([], 1, stdout="", stderr="permission denied")
    monkeypatch.setattr(docker.subprocess, "run", lambda *_, **__: failed)
    with pytest.raises(DockerError, match="permission denied"):
        DockerRunner("docker").former_agent(tmp_path)


ONE = "INFO Generated Id: db-1 | backup action: false | restore action: false\n"
BOTH = ONE + ONE.replace("db-1", "db-2")
FAILURE = "ERROR An error occurred while executing task ping_server: refused"


@pytest.mark.parametrize(
    ("states", "logs", "declared"),
    [
        (["0 running"], ["starting", ONE, BOTH], 2),
        (["2 running"], [ONE], 1),
        (["0 running", "0 running", "1 restarting"], ["starting"], None),
        (["3 restarting"], [BOTH], None),
        (["0 running"], [FAILURE], None),
        (["0 running"], ["starting"], 0),
        (["0 running"], [ONE.replace("db-1", "db-9")], 0),
    ],
)
def declared_databases_come_from_the_exchanges(
    tmp_path, monkeypatch, states, logs, declared
):
    answers = {"inspect": list(states), "logs": list(logs)}

    def run(cmd, **_):
        if cmd[1] == "ps":
            stdout = "agent a1\n"
        else:
            queue = answers[cmd[1]]
            stdout = queue.pop(0) if len(queue) > 1 else queue[0]
        return subprocess.CompletedProcess(cmd, 0, stdout=stdout, stderr="")

    monkeypatch.setattr(docker.subprocess, "run", run)
    monkeypatch.setattr(docker.time, "sleep", lambda _: None)
    runner = DockerRunner("docker")
    assert runner.declared_databases(tmp_path, ["db-1", "db-2"], seconds=4) == declared


def an_agent_that_is_not_running_declares_nothing(tmp_path, monkeypatch):
    runner, _ = _runner_with(monkeypatch)
    assert runner.declared_databases(tmp_path, ["db-1"]) is None


def the_resolved_service_includes_the_overrides(tmp_path, monkeypatch):
    resolved = json.dumps({"services": {"agent": {"image": "x"}}})
    answer = subprocess.CompletedProcess([], 0, stdout=resolved, stderr="")
    monkeypatch.setattr(docker.subprocess, "run", lambda *_, **__: answer)
    assert DockerRunner("docker").resolved_service(tmp_path, "agent") == {"image": "x"}
