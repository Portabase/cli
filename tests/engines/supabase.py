from core.specs import DatabaseSpec
from engines import registry
from engines.supabase import SupabaseEngine
from tests.support import agent_service, field_specs

SUPABASE = registry.get("supabase")
ANSWERS = {
    "label": "Production",
    "host": "aws-0-eu-west-3.pooler.supabase.com",
    "port": 5432,
    "database": "postgres",
    "username": "postgres.abcdefghijklmnop",
    "password": "secret",
}


def attributes():
    assert type(SUPABASE) is SupabaseEngine
    assert (SUPABASE.key, SUPABASE.display, SUPABASE.default_port) == (
        "supabase",
        "Supabase",
        5432,
    )
    assert SUPABASE.template is None
    assert (SUPABASE.auth_variants, SUPABASE.has_modes) == (False, False)
    assert "new, empty Supabase project" in (SUPABASE.warning or "")


def generate(ports):
    spec = SUPABASE.generate(auth=True, ports=ports, answers=ANSWERS)
    assert spec == DatabaseSpec(
        id=spec.id,
        engine="supabase",
        name="Production",
        managed=False,
        host="aws-0-eu-west-3.pooler.supabase.com",
        port=5432,
        database="postgres",
        username="postgres.abcdefghijklmnop",
        password="secret",
    )
    assert SUPABASE.describe(spec) == "aws-0-eu-west-3.pooler.supabase.com:5432"


def env_vars(ports):
    spec = SUPABASE.generate(auth=True, ports=ports, answers=ANSWERS)
    assert SUPABASE.env_vars(spec) == {}


def agent_entry(ports):
    spec = SUPABASE.generate(auth=True, ports=ports, answers=ANSWERS)
    assert SUPABASE.agent_entry(spec) == {
        "name": "Production",
        "database": "postgres",
        "type": "supabase",
        "username": "postgres.abcdefghijklmnop",
        "password": "secret",
        "port": 5432,
        "host": "aws-0-eu-west-3.pooler.supabase.com",
        "generated_id": spec.id,
    }


def fields():
    expected = [
        ("host", "text", None),
        ("port", "int", 5432),
        ("database", "text", "postgres"),
        ("username", "text", None),
        ("password", "secret", None),
    ]
    assert field_specs(SUPABASE.fields_existing()) == expected
    assert SUPABASE.fields_new() == SUPABASE.fields_existing()
    assert SUPABASE.option_fields() == []


def from_existing():
    spec = SUPABASE.from_existing(ANSWERS)
    assert (spec.managed, spec.engine, spec.name) == (False, "supabase", "Production")


def compose_service(render_engine):
    rendered = render_engine("supabase", answers=ANSWERS)
    assert rendered.doc["services"] == {"agent": agent_service()}
    assert "volumes" not in rendered.doc
    assert rendered.databases == [SUPABASE.agent_entry(rendered.spec)]


def compose_service_inline(render_engine):
    rendered = render_engine("supabase", inline=True, answers=ANSWERS)
    assert rendered.doc["services"] == {"agent": agent_service(inline=True)}
