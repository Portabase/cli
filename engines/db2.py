from __future__ import annotations

import re
from typing import Any

from core.errors import ValidationError
from core.fields import Field
from core.specs import DatabaseSpec
from engines.base import DbEngine
from engines.mssql import agent_folder
from services.ports import PortAllocator

DB2_NAME = re.compile(r"[A-Za-z0-9_]+")
REMOTE_HOST = re.compile(r"[A-Za-z0-9._:-]+")
REMOTE_FOLDER = re.compile(r"[A-Za-z0-9_./\\:-]+")


def db2_name(value: str) -> str:
    name = value.strip()
    if not DB2_NAME.fullmatch(name):
        raise ValidationError(
            f"'{value}' is not a Db2 name: use letters, digits and _ only.",
            hint="e.g. TESTDB or db2inst1",
        )
    return name


def optional_db2_name(value: str) -> str:
    return db2_name(value) if value.strip() else ""


def remote(answers: dict[str, Any]) -> bool:
    return bool(str(answers.get("host") or "").strip())


def optional_agent_folder(value: str) -> str:
    return agent_folder(value) if value.strip() else ""


class Db2Engine(DbEngine):
    key, display = "db2", "IBM Db2"
    template = None
    has_modes = False
    label_default = "IBM Db2"
    warning = (
        "Without a host, the agent backs up Db2 with the db2 command line of the Db2 "
        "server itself: copy the generated databases.json entry to an agent installed "
        "natively on the Db2 server (as root or as the instance owner). With a host, "
        "the agent reaches a remote Db2 server, but its image needs IBM's Db2 Runtime "
        "Client (amd64 only, see the docs) and a folder shared with the server. "
        "Requires agent 1.29.0 or later."
    )

    def fields_existing(self) -> list[Field]:
        return [
            Field(
                "database", "Database alias (e.g. TESTDB)", "text", validator=db2_name
            ),
            Field(
                "host",
                "Host of a remote Db2 server (empty: the agent runs on the Db2 server)",
                "text",
                default="",
                validator=str.strip,
            ),
            Field("port", "Port", "int", default=50000, when=remote),
            Field(
                "username",
                "Username (required with a host; empty: operating system authentication of the instance owner)",
                "text",
                default="",
                validator=optional_db2_name,
            ),
            Field("password", "Password", "secret", default=""),
        ]

    def fields_new(self) -> list[Field]:
        return self.fields_existing()

    def option_fields(self) -> list[Field]:
        return [
            Field(
                "instance",
                "Instance owner",
                "text",
                default="db2inst1",
                validator=db2_name,
                help="Operating system user that owns the Db2 instance (the client instance with a host).",
            ),
            Field(
                "bak_server_path",
                "Shared folder as the Db2 server sees it (remote host only)",
                "text",
                default="",
                validator=str.strip,
                help="e.g. /database/portabase. The instance owner must be able to write there.",
            ),
            Field(
                "bak_agent_path",
                "Same folder on the agent host (absolute, remote host only)",
                "text",
                default="",
                validator=optional_agent_folder,
                help="e.g. /mnt/db2-backups. Mounted into the agent at the same path.",
            ),
        ]

    def generate(
        self, *, auth: bool, ports: PortAllocator, answers: dict[str, Any]
    ) -> DatabaseSpec:
        return self.from_existing(answers)

    def from_existing(self, answers: dict[str, Any]) -> DatabaseSpec:
        host = str(answers.get("host") or "").strip()
        if host:
            options = answers.get("options") or {}
            missing = [
                name for name in ("username", "password") if not answers.get(name)
            ] + [
                name
                for name in ("bak_server_path", "bak_agent_path")
                if not str(options.get(name) or "").strip()
            ]
            if missing:
                raise ValidationError(
                    f"A remote Db2 server needs {', '.join(missing)}.",
                    hint="-o bak_server_path=/database/portabase -o bak_agent_path=/mnt/db2-backups",
                )
            checks = [
                ("host", host, REMOTE_HOST),
                ("username", str(answers.get("username")), DB2_NAME),
            ] + [
                (name, str(options.get(name)).strip(), REMOTE_FOLDER)
                for name in ("bak_server_path", "bak_agent_path")
            ]
            for name, value, pattern in checks:
                if not pattern.fullmatch(value):
                    raise ValidationError(
                        f"{name} '{value}' has characters the agent refuses.",
                        hint="Use letters, digits and . _ : - (host), _ (username), _ . / \\ : - (folders), no spaces.",
                    )
        return DatabaseSpec(
            id=self.new_id(),
            engine=self.key,
            name=answers.get("label") or self.label_default,
            managed=False,
            host=host or None,
            port=(answers.get("port") or 50000) if host else None,
            database=answers["database"],
            username=answers.get("username") or None,
            password=answers.get("password") or None,
        )

    def env_vars(self, spec: DatabaseSpec) -> dict[str, str]:
        return {}

    def agent_entry(self, spec: DatabaseSpec) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "name": spec.name,
            "type": self.key,
            "database": spec.database or "",
            "generated_id": spec.id,
        }
        if spec.host:
            entry["host"] = spec.host
            entry["port"] = spec.port
        if spec.username:
            entry["username"] = spec.username
            entry["password"] = spec.password or ""
        options = self.non_default_options(spec)
        if options:
            entry["options"] = options
        return entry

    @staticmethod
    def mount_for(spec: DatabaseSpec) -> tuple[str, str] | None:
        path = spec.options.get("bak_agent_path")
        return (path, path) if path else None

    def describe(self, spec: DatabaseSpec) -> str:
        location = f" on {spec.host}:{spec.port}" if spec.host else ""
        return f"database: {spec.database}{location}"
