from __future__ import annotations

from typing import Any

from core.fields import Field
from core.specs import DatabaseSpec
from engines.base import DbEngine
from services.ports import PortAllocator


class SupabaseEngine(DbEngine):
    key, display, default_port = "supabase", "Supabase", 5432
    template = None
    has_modes = False
    label_default = "Supabase"
    warning = (
        "Existing Supabase project only. Use the session pooler "
        "(aws-0-<region>.pooler.supabase.com:5432, user postgres.<project-ref>) or the "
        "direct connection, not the transaction pooler (6543). A restore only "
        "succeeds on a new, empty Supabase project. Requires agent 1.29.0 or later."
    )

    def fields_existing(self) -> list[Field]:
        return [
            Field("host", "Host (e.g. aws-0-eu-west-3.pooler.supabase.com)", "text"),
            Field("port", "Port", "int", default=self.default_port),
            Field("database", "Database Name", "text", default="postgres"),
            Field("username", "Username (e.g. postgres.<project-ref>)", "text"),
            Field("password", "Password", "secret"),
        ]

    def fields_new(self) -> list[Field]:
        return self.fields_existing()

    def generate(
        self, *, auth: bool, ports: PortAllocator, answers: dict[str, Any]
    ) -> DatabaseSpec:
        return self.from_existing(answers)

    def env_vars(self, spec: DatabaseSpec) -> dict[str, str]:
        return {}
