import pytest

from services.compose_facts import (
    CA_BUNDLE_IN_CONTAINER,
    GENERATED_MARKER,
    ComposeFacts,
)


def _facts(tmp_path, text):
    path = tmp_path / "docker-compose.yml"
    path.write_text(text, encoding="utf-8")
    return ComposeFacts(path)


def missing_file(tmp_path):
    facts = ComposeFacts(tmp_path / "docker-compose.yml")
    assert not facts.exists
    assert not facts.is_generated
    assert not facts.host_gateway
    assert facts.ca_bundle is None


def generated_marker(tmp_path):
    header = f"{GENERATED_MARKER} 1.0. Do not edit.\nservices: {{}}\n"
    assert _facts(tmp_path, header).is_generated
    assert not _facts(tmp_path, "services: {}\n").is_generated


@pytest.mark.parametrize(
    "text",
    [
        "services:\n  agent:\n    extra_hosts:\n      - localhost:host-gateway\n",
        "services:\n  agent:\n    extra_hosts:\n      localhost: host-gateway\n",
    ],
    ids=["list", "dict"],
)
def host_gateway_detected(tmp_path, text):
    assert _facts(tmp_path, text).host_gateway


@pytest.mark.parametrize(
    "text",
    [
        "services:\n  agent:\n    image: x\n",
        "services:\n  other:\n    extra_hosts: ['localhost:host-gateway']\n",
        "services: []\n",
        "- not a mapping\n",
        "services: [unclosed\n",
    ],
)
def host_gateway_absent(tmp_path, text):
    assert not _facts(tmp_path, text).host_gateway


def ca_bundle_short_syntax(tmp_path):
    text = (
        "services:\n  agent:\n    volumes:\n"
        "      - ./databases.json:/config/config.json\n"
        f"      - ./ca.crt:{CA_BUNDLE_IN_CONTAINER}:ro\n"
    )
    assert _facts(tmp_path, text).ca_bundle == "./ca.crt"


def ca_bundle_long_syntax(tmp_path):
    text = (
        "services:\n  agent:\n    volumes:\n"
        "      - type: bind\n        source: /etc/ca.crt\n"
        f"        target: {CA_BUNDLE_IN_CONTAINER}\n"
    )
    assert _facts(tmp_path, text).ca_bundle == "/etc/ca.crt"


def ca_bundle_absent(tmp_path):
    text = "services:\n  agent:\n    volumes:\n      - ./db.json:/config/config.json\n"
    assert _facts(tmp_path, text).ca_bundle is None


def agent_before_26_05(tmp_path):
    facts = _facts(
        tmp_path,
        "services:\n  app:\n    image: portabase/agent:1.20.0\n"
        "    extra_hosts:\n      - localhost:host-gateway\n",
    )
    assert facts.agent_version == "1.20.0"
    assert facts.host_gateway
    assert not facts.has_renamed_agent


@pytest.mark.parametrize(
    ("image", "version"),
    [
        ("portabase/agent", "latest"),
        ("portabase/agent:latest", "latest"),
        ("ghcr.io/portabase/agent:1.29.2", "1.29.2"),
        ("portabase/agent:1.29.2@sha256:abc", "1.29.2"),
        ("company/agent:3", "latest"),
    ],
)
def agent_version_comes_from_the_image(tmp_path, image, version):
    facts = _facts(tmp_path, f"services:\n  agent:\n    image: {image}\n")
    assert facts.agent_version == version
    assert facts.has_renamed_agent


def an_unrelated_app_service_is_not_an_agent(tmp_path):
    facts = _facts(
        tmp_path,
        "services:\n  app:\n    image: company/app:2\n"
        "    extra_hosts:\n      - localhost:host-gateway\n",
    )
    assert facts.agent_version == "latest"
    assert not facts.host_gateway
    assert not facts.has_renamed_agent
