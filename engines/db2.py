from __future__ import annotations

import re
from typing import Any

from core.errors import ValidationError
from core.fields import Field
from core.specs import DatabaseSpec
from engines.base import DbEngine
from services.ports import PortAllocator

DB2_NAME = re.compile(r"[A-Za-z0-9_]+")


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


class Db2Engine(DbEngine):
    key, display = "db2", "IBM Db2"
    template = None
    has_modes = False
    label_default = "IBM Db2"
    warning = (
        "The agent backs up Db2 with the db2 command line of the Db2 server itself, "
        "so the Docker agent this CLI starts cannot back it up: copy the generated "
        "databases.json entry to an agent installed natively on the Db2 server (as "
        "root or as the instance owner). Requires agent 1.29.0 or later."
    )

    def fields_existing(self) -> list[Field]:
        return [
            Field(
                "database", "Database alias (e.g. TESTDB)", "text", validator=db2_name
            ),
            Field(
                "username",
                "Username (empty: operating system authentication of the instance owner)",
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
                help="Operating system user that owns the Db2 instance.",
            )
        ]

    def generate(
        self, *, auth: bool, ports: PortAllocator, answers: dict[str, Any]
    ) -> DatabaseSpec:
        return self.from_existing(answers)

    def from_existing(self, answers: dict[str, Any]) -> DatabaseSpec:
        return DatabaseSpec(
            id=self.new_id(),
            engine=self.key,
            name=answers.get("label") or self.label_default,
            managed=False,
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
        if spec.username:
            entry["username"] = spec.username
            entry["password"] = spec.password or ""
        options = self.non_default_options(spec)
        if options:
            entry["options"] = options
        return entry

    def describe(self, spec: DatabaseSpec) -> str:
        return f"database: {spec.database}"
