from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from core.utils import decode_edge_key
from services.compose_facts import CONFIG_DIR, ComposeFacts
from services.envfile import EnvFile
from services.project import (
    COMPOSE_FILE,
    DATABASES_FILE,
    ENV_BEFORE_26_05,
    ENV_FILE,
)
from services.renderer import LEGACY_BACKUP

_DEFAULT_MOUNT = f"./{DATABASES_FILE}:{CONFIG_DIR}/config.json"
_SAFE_DIR = re.compile(r"/[\w./-]*\w")
_BEFORE_AGENT_ENVIRONMENT = re.compile(
    r"^(  agent:\n(?:(?!  \S|\S|    extra_hosts:|    environment:).*\n)*)(?=    environment:)",
    re.M,
)


@dataclass
class Repair:
    changes: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    copies: list[Path] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.changes or self.problems)


def repair_agent(
    path: Path, resolved: dict[str, Any], *, former_host_gateway: bool = False
) -> Repair:
    repair = Repair()
    environment = resolved.get("environment") or {}
    compose_path = path / COMPOSE_FILE
    compose = repaired = compose_path.read_text(encoding="utf-8")

    config_dir = str(environment.get("DATA_PATH") or CONFIG_DIR).rstrip("/")
    if _databases_are_out_of_sight(config_dir, resolved.get("volumes") or []):
        mount = f"./{DATABASES_FILE}:{config_dir}/config.json"
        if repaired.count(_DEFAULT_MOUNT) == 1 and _SAFE_DIR.fullmatch(config_dir):
            repaired = repaired.replace(_DEFAULT_MOUNT, mount)
            repair.changes.append(
                f"{DATABASES_FILE} is now mounted in {config_dir}, where the agent "
                "reads it. Until now this agent did not see its databases."
            )
        else:
            repair.problems.append(
                f"The agent reads {config_dir}/config.json, but {DATABASES_FILE} is "
                f"mounted in {CONFIG_DIR}. Mount it as '{mount}'."
            )

    legacy = ComposeFacts(path / LEGACY_BACKUP)
    lost_host = former_host_gateway or (legacy.host_gateway and _uses_localhost(path))
    if lost_host and not _maps_localhost(resolved):
        hosts = '    extra_hosts:\n      - "localhost:host-gateway"\n'
        repaired, count = _BEFORE_AGENT_ENVIRONMENT.subn(
            lambda match: match[1] + hosts, repaired, count=1
        )
        if count:
            repair.changes.append("The agent reaches the Docker host as 'localhost'.")
        else:
            repair.problems.append(
                "The agent no longer reaches the Docker host as 'localhost'. "
                "Add 'localhost:host-gateway' to its extra_hosts."
            )

    env = EnvFile.load(path / ENV_FILE)
    missing = {
        key: value
        for key, value in ENV_BEFORE_26_05.items()
        if key in environment and not environment[key] and not env.get(key)
    }
    if repaired != compose:
        repair.copies.append(_keep_copy(compose_path))
        compose_path.write_text(repaired, encoding="utf-8")
    if missing:
        repair.copies.append(_keep_copy(env.path))
        env.merge(missing)
        env.save()
        repair.changes.append(f"Added to {ENV_FILE}: {', '.join(missing)}.")
    return repair


def _databases_are_out_of_sight(config_dir: str, volumes: list[dict[str, Any]]) -> bool:
    targets = {str(volume.get("target", "")).rstrip("/"): volume for volume in volumes}
    if config_dir == CONFIG_DIR or f"{CONFIG_DIR}/config.json" not in targets:
        return False
    if f"{config_dir}/config.json" in targets:
        return False
    folder = targets.get(config_dir)
    if folder and folder.get("type") == "bind":
        return not (Path(str(folder.get("source"))) / "config.json").exists()
    return folder is None


def _maps_localhost(resolved: dict[str, Any]) -> bool:
    hosts = resolved.get("extra_hosts") or []
    return resolved.get("network_mode") == "host" or any(
        re.split("[:=]", str(host), maxsplit=1)[0] == "localhost" for host in hosts
    )


def _uses_localhost(path: Path) -> bool:
    try:
        data = json.loads((path / DATABASES_FILE).read_text(encoding="utf-8"))
        hosts = {entry.get("host") for entry in data.get("databases", [])}
    except (OSError, ValueError, AttributeError):
        hosts = set()
    key = decode_edge_key(EnvFile.load(path / ENV_FILE).get("EDGE_KEY") or "") or {}
    return "localhost" in hosts or "//localhost" in str(key.get("serverUrl"))


def _keep_copy(file: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    copy = file.with_name(f"{file.name}.{stamp}.bak")
    shutil.copy2(file, copy)
    return copy
