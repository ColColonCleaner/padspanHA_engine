#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The inventory of the Home Assistant inputs: what each engine-bound module reads from Home Assistant today.

    python tools/conversion/ha_inputs.py --out FILE     write the inventory as JSON
    python tools/conversion/ha_inputs.py --check FILE   change nothing; exit 1 if the file is out of date

The engine sees Home Assistant only as data (CONVERSION_PLAN.md, section 4).
So each use of Home Assistant in a module that the module table gives to the
engine, whole or in part, becomes one of three things: an input message from
the bridge, a part that stays in the bridge, or code that goes.

The tool reads each such module with ast and counts two kinds of use:

    imports   each `homeassistant` module that the file imports, with the names that it takes
    hass      each attribute chain on a `hass` object, such as `hass.states.get`, to its third name

Each use gets a group, by the first rule of GROUPS that fits it:

    states       entity states: an input message, kind `entity_states`
    registries   areas, floors, devices and entities: an input message, kind `areas`
    config       the time zone, the units, the location and the language: an input message, kind `home`
    bluetooth    the Bluetooth feed: the bridge's batches
    storage      Home Assistant's Store: the engine's database
    acts         a service call, an event on the bus, a notification, an entity platform: stays in the bridge
    runtime      the event loop, tasks, timers and executor jobs: the engine's own loop
    data         `hass.data`, the integration's own object table: the engine's own objects
    types        the `HomeAssistant` type, `callback` and constants: code that goes
    other        every other use, for a person to read

The inventory describes the legacy build, so the tool reads each module from
the worktree of the starting commit (tools/conversion/legacy.py).
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TABLES = Path(__file__).resolve().with_name("tables")


def legacy_root() -> Path:
    """The worktree of the starting commit."""
    spec = importlib.util.spec_from_file_location("conversion_legacy", ROOT / "tools" / "conversion" / "legacy.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.root()



ENGINE_SIDES = {"engine", "split"}
GROUPS = (
    ("states", ("hass.states", "homeassistant.helpers.event", "homeassistant.helpers.state")),
    ("registries", ("homeassistant.helpers.area_registry", "homeassistant.helpers.floor_registry",
                    "homeassistant.helpers.device_registry", "homeassistant.helpers.entity_registry",
                    "homeassistant.helpers.label_registry")),
    ("config", ("hass.config", "homeassistant.util.dt", "homeassistant.util.unit", "homeassistant.util.location")),
    ("bluetooth", ("homeassistant.components.bluetooth", "homeassistant.components.mqtt", "homeassistant.components.private_ble_device")),
    ("storage", ("homeassistant.helpers.storage",)),
    ("acts", ("hass.services", "hass.bus", "hass.config_entries", "hass.http", "hass.components", "homeassistant.components",
              "homeassistant.helpers.entity", "homeassistant.helpers.issue_registry", "homeassistant.config_entries",
              "homeassistant.helpers.aiohttp_client", "homeassistant.helpers.network")),
    ("runtime", ("hass.loop", "hass.async_add_executor_job", "hass.async_create_task", "hass.async_create_background_task",
                 "hass.add_job", "hass.async_add_job", "hass.async_run_job", "hass.is_running", "hass.is_stopping", "hass.state")),
    ("data", ("hass.data",)),
    ("types", ("homeassistant.core", "homeassistant.const", "homeassistant.exceptions", "homeassistant.helpers.typing")),
)
# A `from` import of one of these takes modules, not names.
PACKAGES = {"homeassistant", "homeassistant.helpers", "homeassistant.util", "homeassistant.components"}


def group_of(use: str) -> str:
    """The group of one use: the first rule whose prefix the use equals or starts with at a dot."""
    for name, prefixes in GROUPS:
        if any(use == prefix or use.startswith(prefix + ".") for prefix in prefixes):
            return name
    return "other"


def _chain(node: ast.Attribute) -> list[str] | None:
    """The names of an attribute chain, such as ['hass', 'states', 'get'], when it starts at a plain name."""
    parts: list[str] = []
    current: ast.AST = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if not isinstance(current, ast.Name):
        return None
    return [current.id, *reversed(parts)]


def read_module(source: str) -> dict:
    """The uses of Home Assistant in one module's source: imports and `hass` chains, each with its count."""
    tree = ast.parse(source)
    imports: dict[str, set[str]] = {}
    hass: dict[str, int] = {}
    inner: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "homeassistant":
                    imports.setdefault(alias.name, set())
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and (node.module or "").split(".")[0] == "homeassistant":
            if node.module in PACKAGES:
                # `from homeassistant.helpers import area_registry` takes a module, so the name joins the path.
                for alias in node.names:
                    imports.setdefault(f"{node.module}.{alias.name}", set())
            else:
                imports.setdefault(node.module, set()).update(alias.name for alias in node.names)
        elif isinstance(node, ast.Attribute) and id(node) not in inner:
            # The outermost attribute of a chain is met first. Its inner attributes are the same chain, cut short.
            current = node.value
            while isinstance(current, ast.Attribute):
                inner.add(id(current))
                current = current.value
            chain = _chain(node)
            if chain and chain[0] == "hass" and len(chain) > 1:
                use = ".".join(chain[:3])
                hass[use] = hass.get(use, 0) + 1
    return {"imports": {module: sorted(names) for module, names in sorted(imports.items())}, "hass": dict(sorted(hass.items()))}


def build_inventory(sources: dict[str, str], sides: dict[str, str]) -> dict:
    """Each engine-bound module with its uses, and the totals of each group."""
    modules = {}
    totals: dict[str, int] = {}
    for name in sorted(sources):
        if sides.get(name) not in ENGINE_SIDES:
            continue
        uses = read_module(sources[name])
        groups: dict[str, int] = {}
        for module in uses["imports"]:
            groups[group_of(module)] = groups.get(group_of(module), 0) + 1
        for use, count in uses["hass"].items():
            groups[group_of(use)] = groups.get(group_of(use), 0) + count
        if not groups:
            continue
        modules[name] = {"side": sides[name], "groups": dict(sorted(groups.items())), **uses}
        for group, count in groups.items():
            totals[group] = totals.get(group, 0) + count
    return {"totals": dict(sorted(totals.items())), "modules": modules}


def inventory_from_source() -> dict:
    table = json.loads((TABLES / "modules.json").read_text(encoding="utf-8"))["modules"]
    sides = {row["file"]: row["side"] for row in table.values()}
    legacy = legacy_root()
    sources = {path: (legacy / path).read_text(encoding="utf-8") for path in sides}
    return build_inventory(sources, sides)


def render(table: dict) -> str:
    return json.dumps(table, indent=1) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--check", type=Path)
    args = parser.parse_args(argv)
    table = inventory_from_source()
    text = render(table)
    totals = ", ".join(f"{n} {name}" for name, n in table["totals"].items())
    if args.check:
        if not args.check.exists() or args.check.read_text(encoding="utf-8") != text:
            print(f"FAIL: {args.check} is out of date. Run: python tools/conversion/ha_inputs.py --out {args.check}")
            return 1
        print(f"PASS: {args.check} is current: {len(table['modules'])} modules, {totals}")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {args.out}: {len(table['modules'])} modules, {totals}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
