import json
import subprocess

import pytest
import yaml

from commands.lifecycle import RestartCommand, StartCommand
from core.errors import DockerError
from services.docker import DockerRunner, FormerAgent
from services.telemetry import NoopTelemetry
from ui import UI

BEFORE_26_05 = """services:
  app:
    container_name: edge-app
    restart: always
    image: portabase/agent:1.20.0
    extra_hosts:
      - "localhost:host-gateway"
"""


class _Docker(DockerRunner):
    def __init__(self, former=None):
        super().__init__("docker")
        self.former = former
        self.calls = []
        self.running = {"agent": "a1"}
        self.running_after_up = None
        self.declared = 1
        self.checked = False
        self.resolved = {}

    def available(self):
        return True

    def daemon_running(self):
        return True

    def running_containers(self, cwd):
        return self.running

    def former_agent(self, cwd):
        return self.former

    def resolved_service(self, cwd, service):
        return self.resolved

    def declared_databases(self, cwd, ids, seconds=60):
        self.checked = True
        return self.declared

    def remove_container(self, container_id):
        self.calls.append(["remove", container_id])

    def compose(self, cwd, args, *, check=True, capture=False):
        self.calls.append(args)
        if args[0] == "up" and self.running_after_up is not None:
            self.running = self.running_after_up
        return subprocess.CompletedProcess(args, 0, stdout="")


@pytest.fixture
def run():
    def run(command, path, docker):
        ui = UI(non_interactive=True)
        command(ui, NoopTelemetry(), docker).run(path)
        return docker.calls

    return run


@pytest.fixture
def deployed(agent, renderer):
    renderer.render_agent(agent).write(agent.path)
    agent.save_state()
    (agent.path / "databases.json").write_text('{"databases": []}')
    return agent


def _compose(project):
    text = (project.path / "docker-compose.yml").read_text(encoding="utf-8")
    return yaml.safe_load(text)["services"]


@pytest.mark.parametrize("command", [StartCommand, RestartCommand])
def the_former_agent_is_removed_once_the_new_one_is_up(command, deployed, run, capsys):
    former = FormerAgent(id="c1", name="edge-app", host_gateway=True)
    calls = run(command, deployed.path, _Docker(former))
    assert calls[:2] == [["up", "-d"], ["remove", "c1"]]
    assert _compose(deployed)["agent"]["extra_hosts"] == ["localhost:host-gateway"]
    assert "Removed edge-app" in capsys.readouterr().out


@pytest.mark.parametrize("command", [StartCommand, RestartCommand])
def a_folder_without_former_agent_does_not_change(command, deployed, run):
    before = {file.name: file.read_bytes() for file in deployed.path.iterdir()}
    docker = _Docker()
    calls = run(command, deployed.path, docker)
    assert not docker.checked
    assert not any(call[0] == "remove" for call in calls)
    assert {file.name: file.read_bytes() for file in deployed.path.iterdir()} == before


@pytest.mark.parametrize(
    ("declared", "level", "message"),
    [
        (None, "info", "does not reach the dashboard"),
        (0, "info", "declares none of the 1 databases"),
        (0, "error", "its log level is error"),
        (1, "error", None),
        (1, "info", None),
    ],
)
def the_former_agent_stays_until_the_new_one_works(
    deployed, run, declared, level, message
):
    databases = json.dumps({"databases": [{"type": "postgresql", "host": "db"}]})
    (deployed.path / "databases.json").write_text(databases, encoding="utf-8")
    deployed.env.set("LOG_LEVEL", level)
    deployed.save_state()
    docker = _Docker(FormerAgent(id="c1", name="edge-app", host_gateway=False))
    docker.declared = declared
    if message is None:
        assert ["remove", "c1"] in run(StartCommand, deployed.path, docker)
        return
    with pytest.raises(DockerError, match=message) as error:
        run(StartCommand, deployed.path, docker)
    assert "edge-app, is kept" in str(error.value)
    assert docker.calls == [["up", "-d"]]


@pytest.mark.parametrize("problem", ["mount", "localhost"])
def the_former_agent_stays_while_a_problem_remains(deployed, run, problem):
    compose = deployed.path / "docker-compose.yml"
    text = compose.read_text(encoding="utf-8")
    docker = _Docker(FormerAgent(id="c1", name="edge-app", host_gateway=True))
    if problem == "mount":
        text = text.replace("./databases.json:", "$PWD/databases.json:")
        docker.resolved = {
            "environment": {"DATA_PATH": "/data"},
            "volumes": [{"type": "bind", "target": "/config/config.json"}],
            "extra_hosts": ["localhost=host-gateway"],
        }
        expected = "databases.json:/data/config.json"
    else:
        text = text.replace("    environment:", "    extra_hosts: []\n    environment:")
        expected = "localhost:host-gateway"
    compose.write_text(text, encoding="utf-8")
    with pytest.raises(DockerError, match=expected) as error:
        run(RestartCommand, deployed.path, docker)
    assert "edge-app, is kept" in str(error.value)
    assert docker.calls == []


def a_repaired_agent_is_checked_even_without_a_former_one(deployed, run, capsys):
    docker = _Docker()
    docker.resolved = {
        "environment": {"DATA_PATH": "/data"},
        "volumes": [{"type": "bind", "target": "/config/config.json"}],
    }
    docker.declared = 0
    databases = json.dumps({"databases": [{"type": "postgresql", "host": "db"}]})
    (deployed.path / "databases.json").write_text(databases, encoding="utf-8")
    with pytest.raises(DockerError, match="declares none"):
        run(RestartCommand, deployed.path, docker)
    assert _compose(deployed)["agent"]["volumes"] == [
        "./databases.json:/data/config.json"
    ]
    assert "docker-compose.yml." in capsys.readouterr().out


def a_compose_file_that_was_never_rewritten_keeps_its_agent(deployed, run):
    compose = deployed.path / "docker-compose.yml"
    compose.write_text(BEFORE_26_05, encoding="utf-8")
    former = FormerAgent(id="c1", name="edge-app", host_gateway=True)
    assert run(StartCommand, deployed.path, _Docker(former)) == [["up", "-d"]]
    assert compose.read_text(encoding="utf-8") == BEFORE_26_05


def rewriting_the_compose_file_keeps_localhost_and_the_version(deployed, renderer):
    compose = deployed.path / "docker-compose.yml"
    compose.write_text(BEFORE_26_05, encoding="utf-8")
    renderer.render_agent(type(deployed).load(deployed.path)).write(deployed.path)
    service = _compose(deployed)["agent"]
    assert service["image"] == "portabase/agent:1.20.0"
    assert service["extra_hosts"] == ["localhost:host-gateway"]


DASHBOARD = ["db", "portabase"]


@pytest.mark.parametrize(
    ("services", "before", "after", "restarted"),
    [
        (DASHBOARD, {"db": "d1", "portabase": "p1"}, None, [["restart"]]),
        (
            DASHBOARD,
            {"db": "d1", "portabase": "p1"},
            {"db": "d1", "portabase": "p2"},
            [],
        ),
        (
            DASHBOARD,
            {"db": "d1", "portabase": "p1"},
            {"db": "d2", "portabase": "p1"},
            [["restart", "portabase"]],
        ),
        (
            ["agent", "db-pg"],
            {"agent": "a1"},
            {"agent": "a1", "db-pg": "n1"},
            [["restart", "agent"]],
        ),
        (DASHBOARD, {}, {"db": "d1", "portabase": "p1"}, []),
        (
            ["agent"],
            {"agent": "a1", "portabase": "p1"},
            {"agent": "a2", "portabase": "p1"},
            [],
        ),
    ],
    ids=[
        "unchanged",
        "new-image",
        "new-database",
        "added-source",
        "stopped",
        "another-folder-with-the-same-name",
    ],
)
def restart_never_restarts_what_was_just_created(
    deployed, run, services, before, after, restarted
):
    docker = _Docker()
    docker.running, docker.running_after_up = before, after
    content = {"services": {name: {"image": name} for name in services}}
    compose = deployed.path / "docker-compose.yml"
    compose.write_text(yaml.safe_dump(content), encoding="utf-8")
    calls = run(RestartCommand, deployed.path, docker)
    assert calls == [["up", "-d"], *restarted]
