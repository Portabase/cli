from __future__ import annotations

import contextlib
import shutil
from pathlib import Path
from typing import Annotated

import typer

from commands.base import Command
from core.errors import DockerError
from services.agent_repair import Repair, repair_agent
from services.compose_facts import ComposeFacts
from services.docker import DockerRunner, FormerAgent
from services.project import COMPOSE_FILE, DATABASES_FILE, AgentProject
from services.telemetry import Telemetry
from ui import UI

PathArg = Annotated[Path, typer.Argument(help="Path to the component folder")]


class _ComposeCommand(Command):
    panel = "Lifecycle"
    no_args_is_help = True
    verb: str
    compose_args: list[str]
    done: str

    def __init__(self, ui: UI, telemetry: Telemetry, docker: DockerRunner) -> None:
        super().__init__(ui, telemetry)
        self.docker = docker

    def run(self, path: PathArg) -> None:
        path = self.require_project_dir(path)
        self.require_docker(self.docker)
        with self.ui.status(f"{self.verb} {path.name}..."):
            self.docker.compose(path, self.compose_args)
        self.ui.success(self.done)


class _UpCommand(_ComposeCommand):
    compose_args = ["up", "-d"]

    def run(self, path: PathArg) -> None:
        path = self.require_project_dir(path)
        self.require_docker(self.docker)
        former, repair = None, Repair()
        if ComposeFacts(path / COMPOSE_FILE).has_renamed_agent:
            former = self.docker.former_agent(path)
            repair = repair_agent(
                path,
                self.docker.resolved_service(path, "agent"),
                former_host_gateway=bool(former and former.host_gateway),
            )
        for change in repair.changes:
            self.ui.info(change)
        if repair.copies:
            names = ", ".join(copy.name for copy in repair.copies)
            self.ui.info(f"Previous files kept as {names}.")
        if former and repair.problems:
            raise DockerError(
                " ".join(repair.problems) + _kept(former),
                hint=f"Correct {COMPOSE_FILE}, then run this command again.",
            )
        for problem in repair.problems:
            self.ui.warning(problem)
        with self.ui.status(f"{self.verb} {path.name}..."):
            self.converge(path, former, check=bool(former or repair))
        self.ui.success(self.done)

    def converge(self, path: Path, former: FormerAgent | None, *, check: bool) -> None:
        self.docker.compose(path, ["up", "-d"])
        if check:
            self.check_agent(path, former)
        if former:
            self.docker.remove_container(former.id)
            self.ui.warning(
                f"Removed {former.name}, the agent container left by an older CLI. "
                "The new agent has taken over; volumes are kept."
            )

    def check_agent(self, path: Path, former: FormerAgent | None) -> None:
        project = AgentProject.load(path)
        ids = [database.id for database in project.databases]
        level = project.setting("log_level")
        quiet = level in ("warn", "error")
        declared = self.docker.declared_databases(path, ids)
        hint = f"See 'portabase logs {path.name}', then run this command again."
        if declared is None:
            problem = "The agent does not stay up or does not reach the dashboard."
        elif quiet and not declared:
            if not former:
                return
            problem = (
                f"Nothing proves that the new agent works: its log level is {level}."
            )
            hint = (
                f"Run 'portabase agent set {path.name} log_level info', "
                "then run this command again."
            )
        elif ids and not declared:
            problem = (
                f"The agent declares none of the {len(ids)} databases "
                f"of {DATABASES_FILE}: they are not backed up."
            )
        else:
            self.ui.info(f"The agent declares {declared} of {len(ids)} databases.")
            return
        raise DockerError(problem + _kept(former), hint=hint)


def _kept(former: FormerAgent | None) -> str:
    return f" The former agent, {former.name}, is kept." if former else ""


class StartCommand(_UpCommand):
    name, help = "start", "Start a Portabase component."
    verb, done = "Starting", "Started"


class StopCommand(_ComposeCommand):
    name, help = "stop", "Stop a Portabase component."
    verb, compose_args, done = "Stopping", ["stop"], "Stopped"


class RestartCommand(_UpCommand):
    name, help = "restart", "Restart a Portabase component, applying config changes."
    verb, done = "Restarting", "Restarted"

    def converge(self, path: Path, former: FormerAgent | None, *, check: bool) -> None:
        # `compose restart` neither creates services added since the last
        # start nor rereads env_file; `up -d` converges first.
        before = self.docker.running_containers(path)
        super().converge(path, former, check=check)
        after = self.docker.running_containers(path)
        if before == after:
            self.docker.compose(path, ["restart"])
            return
        facts = ComposeFacts(path / COMPOSE_FILE)
        unchanged = [
            service
            for service in ("agent", "portabase")
            if facts.has_service(service)
            and service in before
            and before[service] == after.get(service)
        ]
        if unchanged:
            self.docker.compose(path, ["restart", *unchanged])


class LogsCommand(Command):
    name, help, panel = "logs", "Show the logs of a Portabase component.", "Lifecycle"
    no_args_is_help = True

    def __init__(self, ui: UI, telemetry: Telemetry, docker: DockerRunner) -> None:
        super().__init__(ui, telemetry)
        self.docker = docker

    def run(
        self,
        path: PathArg,
        follow: Annotated[
            bool, typer.Option("--follow/--no-follow", "-f", help="Follow log output")
        ] = True,
    ) -> None:
        path = self.require_project_dir(path)
        self.require_docker(self.docker)
        args = ["logs", "-f"] if follow else ["logs"]
        with contextlib.suppress(KeyboardInterrupt):
            self.docker.compose(path, args, check=False)


class UninstallCommand(Command):
    name = "uninstall"
    help = "Uninstall and delete a Portabase component."
    panel = "Lifecycle"
    no_args_is_help = True

    def __init__(self, ui: UI, telemetry: Telemetry, docker: DockerRunner) -> None:
        super().__init__(ui, telemetry)
        self.docker = docker

    def run(
        self,
        path: PathArg,
        force: Annotated[
            bool, typer.Option("--force", "-f", help="Skip confirmation")
        ] = False,
    ) -> None:
        path = self.require_project_dir(path)
        self.require_docker(self.docker)
        if not force:
            self.ui.warning(
                f"This will delete containers, volumes and all data in {path}."
            )
            self.confirm_or_abort("Are you sure?", default=False)
        with self.ui.status("Uninstalling..."):
            self.docker.compose(path, ["down", "-v"])
            try:
                shutil.rmtree(path)
            except OSError as error:
                self.ui.warning(f"Could not remove directory: {error}")
        self.ui.success("Uninstalled")
