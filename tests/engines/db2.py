import pytest

from core.errors import ValidationError
from core.specs import DatabaseSpec
from engines import registry
from engines.db2 import Db2Engine, db2_name, optional_db2_name
from tests.support import agent_service, field_specs

DB2 = registry.get("db2")
ANSWERS = {
    "label": "Orders",
    "database": "TESTDB",
    "username": "db2inst1",
    "password": "secret",
}


def attributes():
    assert type(DB2) is Db2Engine
    assert (DB2.key, DB2.display, DB2.default_port) == ("db2", "IBM Db2", None)
    assert DB2.template is None
    assert (DB2.auth_variants, DB2.has_modes) == (False, False)
    assert "Db2 server itself" in (DB2.warning or "")


def generate(ports):
    spec = DB2.generate(auth=True, ports=ports, answers=ANSWERS)
    assert spec == DatabaseSpec(
        id=spec.id,
        engine="db2",
        name="Orders",
        managed=False,
        database="TESTDB",
        username="db2inst1",
        password="secret",
    )
    assert DB2.describe(spec) == "database: TESTDB"


def env_vars(ports):
    spec = DB2.generate(auth=True, ports=ports, answers=ANSWERS)
    assert DB2.env_vars(spec) == {}


def agent_entry(ports):
    with_credentials = DB2.generate(auth=True, ports=ports, answers=ANSWERS)
    assert DB2.agent_entry(with_credentials) == {
        "name": "Orders",
        "type": "db2",
        "database": "TESTDB",
        "generated_id": with_credentials.id,
        "username": "db2inst1",
        "password": "secret",
    }
    operating_system_authentication = DB2.from_existing(
        {"database": "TESTDB", "username": "", "password": ""}
    ).with_options({"instance": "db2prod"})
    assert DB2.agent_entry(operating_system_authentication) == {
        "name": "IBM Db2",
        "type": "db2",
        "database": "TESTDB",
        "generated_id": operating_system_authentication.id,
        "options": {"instance": "db2prod"},
    }


def fields():
    assert field_specs(DB2.fields_existing()) == [
        ("database", "text", None),
        ("username", "text", ""),
        ("password", "secret", ""),
    ]
    assert DB2.fields_new() == DB2.fields_existing()
    assert field_specs(DB2.option_fields()) == [("instance", "text", "db2inst1")]


def from_existing():
    spec = DB2.from_existing({"database": "TESTDB"})
    assert (spec.managed, spec.username, spec.password) == (False, None, None)


def compose_service(render_engine):
    rendered = render_engine("db2", answers=ANSWERS)
    assert rendered.doc["services"] == {"agent": agent_service()}
    assert "volumes" not in rendered.doc
    assert rendered.databases == [DB2.agent_entry(rendered.spec)]


def compose_service_inline(render_engine):
    rendered = render_engine("db2", inline=True, answers=ANSWERS)
    assert rendered.doc["services"] == {"agent": agent_service(inline=True)}


def names_reject_shell_characters():
    assert db2_name(" TESTDB ") == "TESTDB"
    assert optional_db2_name("  ") == ""
    for value in ["", "TEST DB", "x;rm -rf /", "$(id)", "db-2"]:
        with pytest.raises(ValidationError):
            db2_name(value)
