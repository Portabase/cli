from __future__ import annotations

import json
import platform
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from core.errors import DockerError
from core.utils import slugify_project_name
from services.compose_facts import FORMER_AGENT_SERVICE, is_agent_image

_START_COMMANDS = {
    "Linux": ["sudo", "systemctl", "start", "docker"],
    "Darwin": ["open", "--background", "-a", "Docker"],
    "Windows": ["cmd", "/c", "start", "docker"],
}

_AGENT_FAILURE = "executing task ping_server"


@dataclass(frozen=True)
class FormerAgent:
    id: str
    name: str
    host_gateway: bool


class DockerRunner:
    def __init__(self, docker_bin: str | None = None) -> None:
        self._bin = docker_bin

    @property
    def binary(self) -> str:
        if self._bin is None:
            found = shutil.which("docker")
            if found is None:
                raise DockerError(
                    "Docker not found (binary missing).",
                    hint="Install Docker: https://docs.docker.com/get-docker/",
                )
            self._bin = found
        return self._bin

    def available(self) -> bool:
        return shutil.which("docker") is not None

    def daemon_running(self) -> bool:
        try:
            subprocess.run(
                [self.binary, "info"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            return True
        except (subprocess.CalledProcessError, OSError):
            return False

    def start_daemon(self, *, wait_seconds: int = 20) -> bool:
        cmd = _START_COMMANDS.get(platform.system())
        if cmd is None:
            return False
        try:
            subprocess.run(cmd, check=True)
        except (subprocess.CalledProcessError, OSError) as error:
            raise DockerError(
                f"Failed to start Docker: {error}", cause=error
            ) from error
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            if self.daemon_running():
                return True
            time.sleep(2)
        return False

    def ensure_network(self, name: str) -> None:
        inspect = subprocess.run(
            [self.binary, "network", "inspect", name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if inspect.returncode == 0:
            return
        try:
            subprocess.run(
                [self.binary, "network", "create", name],
                stdout=subprocess.DEVNULL,
                check=True,
            )
        except subprocess.CalledProcessError as error:
            raise DockerError(
                f"Could not create Docker network '{name}'.", cause=error
            ) from error

    def remove_volume(self, name: str) -> bool:
        proc = subprocess.run(
            [self.binary, "volume", "rm", name],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            return True
        if "no such volume" in (proc.stderr or "").lower():
            return False
        raise DockerError(f"Could not remove volume '{name}': {proc.stderr.strip()}")

    @staticmethod
    def project_name(cwd: Path) -> str:
        return slugify_project_name(cwd.resolve().name)

    def former_agent(self, cwd: Path) -> FormerAgent | None:
        service = f"label=com.docker.compose.service={FORMER_AGENT_SERVICE}"
        ids = self._output("ps", "--all", "--quiet", "--filter", service).split()
        if not ids:
            return None
        for container in json.loads(self._output("inspect", *ids)):
            config = container["Config"]
            folder = config["Labels"].get("com.docker.compose.project.working_dir")
            if (
                folder
                and Path(folder).resolve() == cwd.resolve()
                and is_agent_image(config["Image"])
            ):
                hosts = container["HostConfig"].get("ExtraHosts") or []
                return FormerAgent(
                    id=container["Id"],
                    name=container["Name"].lstrip("/"),
                    host_gateway=any("host-gateway" in host for host in hosts),
                )
        return None

    def resolved_service(self, cwd: Path, service: str) -> dict:
        resolved = self.compose(cwd, ["config", "--format", "json"], capture=True)
        return json.loads(resolved.stdout)["services"][service]

    def declared_databases(
        self, cwd: Path, ids: list[str], seconds: int = 60
    ) -> int | None:
        """How many of these databases the agent declared, None when it fails."""
        container_id = self.running_containers(cwd).get("agent")
        if container_id is None:
            return None
        fields = "{{.RestartCount}} {{.State.Status}}"
        initial = self._output("inspect", "--format", fields, container_id)
        declared, logs = 0, ""
        for _ in range(seconds):
            state = self._output("inspect", "--format", fields, container_id)
            if state != initial or "running" not in state:
                return None
            logs = self._output("logs", "--since", "11m", container_id, merge=True)
            previous = declared
            declared = sum(f"Generated Id: {id} |" in logs for id in ids)
            if declared and declared in (previous, len(ids)):
                return declared
            time.sleep(1)
        return None if _AGENT_FAILURE in logs else declared

    def remove_container(self, container_id: str) -> None:
        self._output("stop", container_id)
        self._output("rm", container_id)

    def running_containers(self, cwd: Path) -> dict[str, str]:
        project = f"label=com.docker.compose.project={self.project_name(cwd)}"
        fields = '{{.Label "com.docker.compose.service"}} {{.ID}}'
        listed = self._output("ps", "--filter", project, "--format", fields)
        return dict(line.split() for line in listed.splitlines())

    def _output(self, *args: str, merge: bool = False) -> str:
        proc = subprocess.run(
            [self.binary, *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT if merge else subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode != 0:
            raise DockerError(
                f"docker {args[0]} failed: {(proc.stderr or proc.stdout).strip()}"
            )
        return proc.stdout

    def compose(
        self,
        cwd: Path,
        args: list[str],
        *,
        check: bool = True,
        capture: bool = False,
    ) -> subprocess.CompletedProcess:
        cmd = [self.binary, "compose", "-p", self.project_name(cwd), *args]
        try:
            return subprocess.run(
                cmd,
                cwd=cwd,
                check=check,
                capture_output=capture,
                text=capture,
            )
        except subprocess.CalledProcessError as error:
            raise DockerError(
                f"docker compose {' '.join(args)} failed (exit {error.returncode}).",
                hint=f"Run it manually in {cwd} to see the full output.",
                cause=error,
            ) from error
        except OSError as error:
            raise DockerError(f"Could not run docker: {error}", cause=error) from error
