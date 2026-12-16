import re
from typing import cast

import pytest

from core.errors import ValidationError
from core.specs import DatabaseSpec
from engines import registry
from engines.postgresql import PostgresEngine
from tests.support import EXISTING_ANSWERS, field_specs
from ui.components.prompt import Prompt
from ui.form import Form

PG = registry.get("postgresql")
HEALTH = {"interval": "10s", "timeout": "5s", "retries": 5}


def attributes():
    assert type(PG) is PostgresEngine
    assert (PG.key, PG.display, PG.default_port) == ("postgresql", "PostgreSQL", 5432)
    assert PG.template == "engines/postgresql.yml.j2"
    assert (PG.auth_variants, PG.has_modes, PG.warning) == (False, True, None)


def generate(ports):
    spec = PG.generate(auth=True, ports=ports, answers={})
    assert re.fullmatch(r"db-pg-[0-9a-f]{4}", spec.host or "")
    assert re.fullmatch(r"pg_[0-9a-f]{8}", spec.database or "")
    assert len(spec.password or "") == 16
    assert spec == DatabaseSpec(
        id=spec.id,
        engine="postgresql",
        name=spec.database or "",
        managed=True,
        host=spec.host,
        port=5432,
        host_port=40000,
        database=spec.database,
        username="admin",
        password=spec.password,
    )
    assert PG.describe(spec) == f"{spec.host}:5432"


def env_vars(ports):
    spec = PG.generate(auth=True, ports=ports, answers={})
    prefix = spec.env_prefix
    assert PG.env_vars(spec) == {
        f"{prefix}_PORT": "40000",
        f"{prefix}_DB": spec.database,
        f"{prefix}_USER": "admin",
        f"{prefix}_PASS": spec.password,
    }


def agent_entry(ports):
    spec = PG.generate(auth=True, ports=ports, answers={})
    assert PG.agent_entry(spec) == {
        "name": spec.name,
        "database": spec.database,
        "type": "postgresql",
        "username": "admin",
        "password": spec.password,
        "port": 5432,
        "host": spec.host,
        "generated_id": spec.id,
    }


def fields():
    assert field_specs(PG.fields_existing()) == [
        ("host", "text", "localhost"),
        ("port", "int", 5432),
        ("database", "text", None),
        ("username", "text", None),
        ("password", "secret", ""),
    ]
    assert PG.fields_new() == []
    assert field_specs(PG.option_fields()) == [
        ("keep_ownership", "bool", False),
        ("clean_mode", "choice", "clean"),
        ("exclude_tables", "list", []),
        ("exclude_schemas", "list", []),
        ("ssl_mode", "choice", "disable"),
        ("ssl_root_cert", "text", None),
        ("ssl_cert", "text", ""),
        ("ssl_key", "text", None),
    ]
    assert PG.option_fields()[1].choices == (
        "clean",
        "none",
        "drop_schemas",
        "drop_database",
    )


def from_existing():
    spec = PG.from_existing({**EXISTING_ANSWERS, "label": "Prod"})
    assert spec == DatabaseSpec(
        id=spec.id,
        engine="postgresql",
        name="Prod",
        host="db.example",
        port=1234,
        database="app",
        username="u",
        password="p",
    )
    assert PG.from_existing(EXISTING_ANSWERS).name == "External DB"


def compose_service(render_engine):
    rendered = render_engine("postgresql")
    assert rendered.service == {
        "image": "postgres:17-alpine",
        "restart": "unless-stopped",
        "networks": ["portabase"],
        "ports": [f"{rendered.var('PORT')}:5432"],
        "volumes": [f"{rendered.spec.host}-data:/var/lib/postgresql/data"],
        "environment": [
            f"POSTGRES_DB={rendered.var('DB')}",
            f"POSTGRES_USER={rendered.var('USER')}",
            f"POSTGRES_PASSWORD={rendered.var('PASS')}",
        ],
        "healthcheck": {
            "test": [
                "CMD-SHELL",
                f"pg_isready -U {rendered.var('USER')} -d {rendered.var('DB')}",
            ],
            **HEALTH,
        },
    }


def compose_service_inline(render_engine):
    rendered = render_engine("postgresql", inline=True)
    assert rendered.service["ports"] == ["40000:5432"]
    assert rendered.service["environment"] == [
        f"POSTGRES_DB={rendered.spec.database}",
        "POSTGRES_USER=admin",
        f"POSTGRES_PASSWORD={rendered.spec.password}",
    ]


def only_non_default_options_reach_the_agent(ports):
    options = {"keep_ownership": True, "clean_mode": "clean", "unknown": 1}
    spec = PG.generate(auth=True, ports=ports, answers={"options": options})
    assert spec.options == options
    assert PG.non_default_options(spec) == {"keep_ownership": True}
    assert PG.agent_entry(spec)["options"] == {"keep_ownership": True}
    assert "options" not in PG.agent_entry(spec.with_options({"clean_mode": "clean"}))


def exclude_options_are_comma_separated_pattern_lists(ports):
    form = Form(cast(Prompt, None), non_interactive=True)
    options = form.collect(
        PG.option_fields(),
        {
            "exclude_tables": " public.search_index__*, ,audit.tmp_* ",
            "exclude_schemas": "-x",
        },
    )
    assert options["exclude_tables"] == ["public.search_index__*", "audit.tmp_*"]
    assert options["exclude_schemas"] == ["-x"]

    spec = PG.generate(auth=True, ports=ports, answers={"options": options})
    assert PG.agent_entry(spec)["options"] == {
        "exclude_tables": ["public.search_index__*", "audit.tmp_*"],
        "exclude_schemas": ["-x"],
    }

    defaults = form.collect(PG.option_fields(), {"exclude_tables": " , "})
    assert defaults["exclude_tables"] == defaults["exclude_schemas"] == []
    assert "options" not in PG.agent_entry(spec.with_options(defaults))


FORM = Form(cast(Prompt, None), non_interactive=True)


def verify_full_reaches_the_agent():
    options = FORM.collect(
        PG.option_fields(),
        {"ssl_mode": "verify-full", "ssl_root_cert": " /certs/ca.crt "},
    )
    spec = PG.from_existing(EXISTING_ANSWERS).with_options(options)
    assert PG.agent_entry(spec)["options"] == {
        "ssl_mode": "verify-full",
        "ssl_root_cert": "/certs/ca.crt",
    }


def client_certificate_without_password_reaches_the_agent():
    answers = FORM.collect(
        PG.fields_existing(),
        {"host": "db", "port": "5432", "database": "app", "username": "certuser"},
    )
    assert answers["password"] == ""
    options = FORM.collect(
        PG.option_fields(),
        {
            "ssl_mode": "require",
            "ssl_cert": "/certs/client.crt",
            "ssl_key": "/certs/client.key",
        },
    )
    entry = PG.agent_entry(PG.from_existing(answers).with_options(options))
    assert entry["password"] == ""
    assert entry["options"] == {
        "ssl_mode": "require",
        "ssl_cert": "/certs/client.crt",
        "ssl_key": "/certs/client.key",
    }


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        ({"ssl_mode": "verify-ca"}, "Missing --ssl-root-cert"),
        ({"ssl_mode": "verify-full", "ssl_root_cert": " "}, "path on the agent"),
        ({"ssl_mode": "require", "ssl_cert": "/c.crt"}, "Missing --ssl-key"),
        ({"ssl_cert": "/c.crt"}, "does not apply"),
        ({"ssl_mode": "require", "ssl_root_cert": "/ca.crt"}, "does not apply"),
        ({"ssl_mode": "allow"}, "Invalid value"),
    ],
)
def tls_options_are_checked(answers, message):
    with pytest.raises(ValidationError, match=message):
        FORM.collect(PG.option_fields(), answers)


@pytest.mark.parametrize("ssl_mode", ["require", "verify-ca", "verify-full"])
def new_database_refuses_server_tls(ports, ssl_mode):
    options = {"ssl_mode": ssl_mode, "ssl_root_cert": "/certs/ca.crt"}
    with pytest.raises(ValidationError, match="accepts TLS"):
        PG.generate(auth=True, ports=ports, answers={"options": options})


def new_database_keeps_prefer(ports):
    spec = PG.generate(
        auth=True, ports=ports, answers={"options": {"ssl_mode": "prefer"}}
    )
    assert isinstance(spec, DatabaseSpec)


def verify_ca_refuses_the_system_trust_store():
    options = {"ssl_mode": "verify-ca", "ssl_root_cert": "system"}
    with pytest.raises(ValidationError, match="verify-full"):
        PG.from_existing({**EXISTING_ANSWERS, "options": options})


def verify_full_accepts_the_system_trust_store():
    options = {"ssl_mode": "verify-full", "ssl_root_cert": "system"}
    assert isinstance(
        PG.from_existing({**EXISTING_ANSWERS, "options": options}), DatabaseSpec
    )


def blank_client_certificate_means_none():
    options = FORM.collect(
        PG.option_fields(), {"ssl_mode": "require", "ssl_cert": "  "}
    )
    assert options["ssl_cert"] == ""
    assert "ssl_key" not in options
