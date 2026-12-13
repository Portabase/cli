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
REMOTE_OPTIONS = {
    "bak_server_path": "/database/portabase",
    "bak_agent_path": "/mnt/db2",
}
REMOTE_ANSWERS = {
    **ANSWERS,
    "host": "db2.internal",
    "port": 50000,
    "options": REMOTE_OPTIONS,
}


def attributes():
    assert type(DB2) is Db2Engine
    assert (DB2.key, DB2.display, DB2.default_port) == ("db2", "IBM Db2", None)
    assert DB2.template is None
    assert (DB2.auth_variants, DB2.has_modes) == (False, False)
    warning = DB2.warning or ""
    assert "Db2 server" in warning and "IBM" in warning and "host" in warning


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
        ("host", "text", ""),
        ("port", "int", 50000),
        ("username", "text", ""),
        ("password", "secret", ""),
    ]
    assert DB2.fields_new() == DB2.fields_existing()
    assert field_specs(DB2.option_fields()) == [
        ("instance", "text", "db2inst1"),
        ("bak_server_path", "text", ""),
        ("bak_agent_path", "text", ""),
    ]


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


def remote_entry_carries_host_port_and_folders():
    spec = DB2.from_existing(REMOTE_ANSWERS).with_options(REMOTE_OPTIONS)
    entry = DB2.agent_entry(spec)
    assert (entry["host"], entry["port"]) == ("db2.internal", 50000)
    assert entry["options"] == REMOTE_OPTIONS
    assert DB2.describe(spec) == "database: TESTDB on db2.internal:50000"


def remote_mounts_the_shared_folder_on_the_agent():
    on_server = DB2.from_existing(ANSWERS)
    assert DB2.mount_for(on_server) is None
    remote = DB2.from_existing(REMOTE_ANSWERS).with_options(REMOTE_OPTIONS)
    assert DB2.mount_for(remote) == ("/mnt/db2", "/mnt/db2")


@pytest.mark.parametrize(
    "missing",
    [
        {"username": ""},
        {"password": ""},
        {"options": {**REMOTE_OPTIONS, "bak_server_path": ""}},
        {"options": {**REMOTE_OPTIONS, "bak_agent_path": ""}},
    ],
)
def remote_needs_credentials_and_folders(missing):
    with pytest.raises(ValidationError):
        DB2.from_existing({**REMOTE_ANSWERS, **missing})


@pytest.mark.parametrize(
    "bad",
    [
        {"host": "db2 server"},
        {"username": "john.doe"},
        {"options": {**REMOTE_OPTIONS, "bak_server_path": "D:\\Db2 Backups"}},
        {"options": {**REMOTE_OPTIONS, "bak_agent_path": "/mnt/my share"}},
    ],
)
def remote_refuses_characters_the_agent_rejects(bad):
    with pytest.raises(ValidationError):
        DB2.from_existing({**REMOTE_ANSWERS, **bad})


def remote_accepts_underscores_and_windows_folders():
    answers = {
        **REMOTE_ANSWERS,
        "host": "db2_server",
        "options": {**REMOTE_OPTIONS, "bak_server_path": "D:\\Db2Backups"},
    }
    assert DB2.from_existing(answers).host == "db2_server"
