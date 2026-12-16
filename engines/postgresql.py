from __future__ import annotations

from typing import Any

from core.errors import ValidationError
from core.fields import Field
from core.specs import DatabaseSpec
from engines.base import StandardSqlEngine
from services.ports import PortAllocator

# Physical restores write a data directory into RESTORE_PATH on the agent.
RESTORE_MOUNT = ("./restores", "/restores")


def physical_only(answers: dict[str, Any]) -> bool:
    return answers.get("method") == "physical"


def at_least_one_day(value: int) -> int:
    if value < 1:
        raise ValidationError("full_every_days must be at least 1.")
    return value


TLS_MODES = ("disable", "prefer", "require", "verify-ca", "verify-full")


def tls_enabled(answers: dict[str, Any]) -> bool:
    return answers.get("ssl_mode", "disable") != "disable"


def server_certificate_checked(answers: dict[str, Any]) -> bool:
    return answers.get("ssl_mode") in ("verify-ca", "verify-full")


def client_certificate_set(answers: dict[str, Any]) -> bool:
    return bool(answers.get("ssl_cert"))


def required_path(value: str) -> str:
    path = value.strip()
    if not path:
        raise ValidationError("A path on the agent is required here.")
    return path


def check_tls(options: dict[str, Any], new_database: bool) -> None:
    ssl_mode = options.get("ssl_mode", "disable")
    if new_database and ssl_mode in ("require", "verify-ca", "verify-full"):
        raise ValidationError(
            f"ssl_mode={ssl_mode} needs a server that accepts TLS, and the "
            "database the CLI creates does not.",
            hint="Use --mode existing, or ssl_mode disable or prefer for a new database.",
        )
    if ssl_mode == "verify-ca" and options.get("ssl_root_cert") == "system":
        raise ValidationError(
            "ssl_root_cert=system needs ssl_mode=verify-full.",
            hint="Use verify-full with system, or a CA file with verify-ca.",
        )


def tls_fields() -> list[Field]:
    return [
        Field(
            "ssl_mode",
            "TLS mode",
            "choice",
            default="disable",
            choices=TLS_MODES,
            help=(
                "Same meaning as libpq sslmode. require encrypts without checking "
                "the server; verify-ca checks its certificate, verify-full also "
                "checks the host name. Requires Agent 1.29.0+."
            ),
        ),
        Field(
            "ssl_root_cert",
            "Root certificate (path on the agent, or system)",
            "text",
            validator=required_path,
            when=server_certificate_checked,
            help="CA certificate that signed the server certificate, or system for the trust store of the agent.",
        ),
        Field(
            "ssl_cert",
            "Client certificate (path on the agent, empty for none)",
            "text",
            default="",
            validator=str.strip,
            when=tls_enabled,
            help="For certificate authentication. Leave the password empty if the server only checks the certificate.",
        ),
        Field(
            "ssl_key",
            "Client key (path on the agent)",
            "text",
            validator=required_path,
            when=client_certificate_set,
        ),
    ]


def with_optional_password(fields: list[Field]) -> list[Field]:
    return [
        Field(
            "password",
            "Password (empty for certificate authentication)",
            "secret",
            default="",
        )
        if field.name == "password"
        else field
        for field in fields
    ]


def pitr_enabled(answers: dict[str, Any]) -> bool:
    return bool(answers.get("pitr"))


def ship_interval_in_range(value: int) -> int:
    if not 10 <= value <= 3600:
        raise ValidationError("log_ship_seconds must be between 10 and 3600.")
    return value


class PostgresEngine(StandardSqlEngine):
    key, display, default_port = "postgresql", "PostgreSQL", 5432
    template, slug, db_prefix = "engines/postgresql.yml.j2", "pg", "pg"

    def fields_existing(self) -> list[Field]:
        return with_optional_password(super().fields_existing())

    def generate(
        self, *, auth: bool, ports: PortAllocator, answers: dict[str, Any]
    ) -> DatabaseSpec:
        check_tls(answers.get("options", {}), new_database=True)
        return super().generate(auth=auth, ports=ports, answers=answers)

    def from_existing(self, answers: dict[str, Any]) -> DatabaseSpec:
        check_tls(answers.get("options", {}), new_database=False)
        return super().from_existing(answers)

    def option_fields(self) -> list[Field]:
        return [
            Field(
                "keep_ownership",
                "Keep ownership?",
                "bool",
                default=False,
                help=(
                    "Applies to restores. When enabled, owners and grants are restored "
                    "as in the backup: restore as a superuser. By default restored "
                    "objects belong to the user the agent connects with, so use the "
                    "role your application connects with."
                ),
            ),
            Field(
                "clean_mode",
                "Clean mode",
                "choice",
                default="clean",
                choices=("clean", "none", "drop_schemas", "drop_database"),
                help=(
                    "How the target database is cleaned before a restore. clean: "
                    "pg_restore --clean --if-exists. none: no pre-clean. drop_schemas: "
                    "drop every non-system schema CASCADE (works on managed Postgres). "
                    "drop_database: DROP DATABASE + CREATE DATABASE — requires CREATEDB "
                    "or superuser; most managed providers do not allow it."
                ),
            ),
            Field(
                "exclude_tables",
                "Exclude tables",
                "list",
                default=[],
                help=(
                    "Comma-separated pg_dump patterns (--exclude-table), e.g. "
                    "public.search_index__*. Leave empty to dump every table. "
                    "Excluded tables are dropped on restore with drop_schemas or "
                    "drop_database. Requires Agent 1.23.0+."
                ),
            ),
            Field(
                "exclude_schemas",
                "Exclude schemas",
                "list",
                default=[],
                help=(
                    "Comma-separated pg_dump patterns (--exclude-schema). Leave empty "
                    "to dump every schema. Requires Agent 1.23.0+."
                ),
            ),
            *tls_fields(),
        ]


class PostgresClusterEngine(StandardSqlEngine):
    key, display, default_port = "postgresql-cluster", "PostgreSQL Cluster", 5432
    template, slug, db_prefix = "engines/postgresql-cluster.yml.j2", "pg", "pg"
    warning = (
        "Postgres Cluster with the archive method uses pg_dumpall, which dumps all "
        "databases and global objects (roles, tablespaces): the user must be a "
        "Postgres superuser. The physical method needs PostgreSQL 17+, a role "
        "with REPLICATION, a pg_hba.conf replication line and summarize_wal = on."
    )

    def option_fields(self) -> list[Field]:
        return [
            Field(
                "method",
                "Backup method",
                "choice",
                default="archive",
                choices=("archive", "physical"),
                help=(
                    "archive: pg_dumpall of every database (default). physical: "
                    "pg_basebackup of the whole cluster, a full backup then "
                    "incrementals holding only the changed blocks (PostgreSQL 17+). Restores rebuild "
                    "a data directory in ./restores on the agent host. Requires "
                    "Agent 1.27.0+ and Dashboard 1.37.0+. Cannot be changed later."
                ),
            ),
            Field(
                "full_every_days",
                "Start a new full backup every N days",
                "int",
                default=7,
                validator=at_least_one_day,
                when=physical_only,
                help=(
                    "The next backup is a new full once the chain's full is this "
                    "old. Not applied while the source has a full backup schedule "
                    "in the dashboard."
                ),
            ),
            Field(
                "pitr",
                "Enable point-in-time recovery?",
                "bool",
                default=False,
                when=physical_only,
                skipped_message="pitr needs method=physical.",
                help=(
                    "Continuously archive the write-ahead log so a restore can stop "
                    "at any moment, not only at a backup."
                ),
            ),
            Field(
                "log_ship_seconds",
                "Log shipping interval (seconds)",
                "int",
                default=60,
                validator=ship_interval_in_range,
                when=pitr_enabled,
                skipped_message="log_ship_seconds needs pitr.",
                help=(
                    "How often archived write-ahead log is sent to the dashboard, "
                    "between 10 and 3600 seconds."
                ),
            ),
            *tls_fields(),
        ]

    def fields_existing(self) -> list[Field]:
        return with_optional_password(super().fields_existing())

    @staticmethod
    def mount_for(spec: DatabaseSpec) -> tuple[str, str] | None:
        return RESTORE_MOUNT if physical_only(spec.options) else None

    def generate(
        self, *, auth: bool, ports: PortAllocator, answers: dict[str, Any]
    ) -> DatabaseSpec:
        check_tls(answers.get("options", {}), new_database=True)
        if physical_only(answers.get("options", {})):
            # ponytail: a managed container would need summarize_wal and a
            # replication pg_hba.conf line; refuse until someone asks for it.
            raise ValidationError(
                "The physical method needs a server set up for replication, so it "
                "only works on an existing database.",
                hint="Use --mode existing, or the archive method for a new database.",
            )
        return super().generate(auth=auth, ports=ports, answers=answers)

    def from_existing(self, answers: dict[str, Any]) -> DatabaseSpec:
        check_tls(answers.get("options", {}), new_database=False)
        return super().from_existing(answers)
