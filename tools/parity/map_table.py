#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The map from a parity row to its place in the rebuild (CONVERSION_PLAN.md, section 11).

    python tools/parity/map_table.py --out FILE     write the map as JSON
    python tools/parity/map_table.py --check FILE   change nothing; exit 1 if the file is out of date

A parity row gives no side and no screen. This tool derives both from what the
row names:

    sides   `engine` or `bridge` for each Python module of the row, by the module table, and for each
            command of the row, by the command table. A split module gives both. `client` for each
            file of the panel. `bridge` for a blueprint and for a file of the integration that is no
            module, such as Home Assistant's own texts. `tools` for a row that names only files of
            the repository's tools, scripts, documents and tests.
    views   the legacy view files of the row, as the names under www/padspan-ha/views/.

A file of command handlers gives no side by itself: its commands do. A module
that the rebuild does not carry gives none. A row whose files and commands
give no side at all is a fault, and no map is written then.

    topics  the topics of the row: the topic of each of its commands that is a legacy read with the fate
            `topic`, by tools/conversion/tables/topics.json.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIST = Path(__file__).resolve().with_name("list")
TABLES = ROOT / "tools" / "conversion" / "tables"
PACKAGE = "custom_components/padspan_ha/"
PANEL = PACKAGE + "www/"
VIEWS = PANEL + "padspan-ha/views/"
MODULE_SIDES = {"engine": ("engine",), "split": ("engine", "bridge"), "bridge": ("bridge",), "command": (), "retire": ()}
TOOLING = ("tools/", "scripts/", "docs/", "tests/", "tests_ha/")
ORDER = ("engine", "bridge", "client", "tools")


def place(row: dict, module_sides: dict[str, str], command_sides: dict[str, str], command_topics: dict[str, str] | None = None) -> dict:
    """One row's sides, views and topics."""
    sides: set[str] = set()
    views: set[str] = set()
    for path in row["files"]:
        if path.startswith(PANEL):
            sides.add("client")
            if path.startswith(VIEWS) and path.endswith(".js"):
                views.add(path[len(VIEWS):-3])
        elif path in module_sides:
            sides.update(MODULE_SIDES[module_sides[path]])
        elif path.startswith("blueprints/") or (path.startswith(PACKAGE) and not path.endswith(".py")):
            # A blueprint, and a file of the integration that is no module, such as Home Assistant's own texts.
            sides.add("bridge")
    for command in row["commands"]:
        if command in command_sides:
            sides.add(command_sides[command])
    if not sides and row["files"] and all(path.startswith(TOOLING) for path in row["files"]):
        sides.add("tools")
    topics = sorted({(command_topics or {})[command] for command in row["commands"] if command in (command_topics or {})})
    return {"sides": [s for s in ORDER if s in sides], "views": sorted(views), "topics": topics}


def build_map(rows: list[dict], module_sides: dict[str, str], command_sides: dict[str, str],
              command_topics: dict[str, str] | None = None) -> tuple[dict, list[str]]:
    """The map, and the ID of each row with no side."""
    placed = {row["id"]: place(row, module_sides, command_sides, command_topics) for row in rows}
    faults = [f"{row_id}: its files and its commands give no side" for row_id, entry in sorted(placed.items()) if not entry["sides"]]
    counts: dict[str, int] = {}
    for entry in placed.values():
        key = " and ".join(entry["sides"])
        counts[key] = counts.get(key, 0) + 1
    return {"counts": dict(sorted(counts.items())), "rows": dict(sorted(placed.items()))}, faults


def map_from_source(list_folder: Path = LIST, tables: Path = TABLES) -> tuple[dict, list[str]]:
    rows = [row for page in sorted(list_folder.glob("*.json")) for row in json.loads(page.read_text(encoding="utf-8"))]
    modules = json.loads((tables / "modules.json").read_text(encoding="utf-8"))["modules"]
    commands = json.loads((tables / "commands.json").read_text(encoding="utf-8"))["commands"]
    topics = json.loads((tables / "topics.json").read_text(encoding="utf-8"))["topics"]
    command_topics = {read: name for name, topic in topics.items() for read in topic["reads"]}
    return build_map(rows, {m["file"]: m["side"] for m in modules.values()}, {c["type"]: c["side"] for c in commands}, command_topics)


def render(table: dict) -> str:
    return json.dumps(table, indent=1) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--check", type=Path)
    args = parser.parse_args(argv)
    table, faults = map_from_source()
    for fault in faults:
        print(f"FAULT {fault}")
    if faults:
        print(f"no map written: {len(faults)} rows have no side")
        return 1
    text = render(table)
    counts = ", ".join(f"{n} {name}" for name, n in table["counts"].items())
    if args.check:
        if not args.check.exists() or args.check.read_text(encoding="utf-8") != text:
            print(f"FAIL: {args.check} is out of date. Run: python tools/parity/map_table.py --out {args.check}")
            return 1
        print(f"PASS: {args.check} is current: {len(table['rows'])} rows: {counts}")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {args.out}: {len(table['rows'])} rows: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
