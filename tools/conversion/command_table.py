#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The command table: the class, the side and the fate of each legacy websocket command (CONVERSION_PLAN.md, section 6).

    python tools/conversion/command_table.py --out FILE     write the table as JSON
    python tools/conversion/command_table.py --check FILE   change nothing; exit 1 if the file is out of date

The class. A command is `act` when any form of it can change stored data, a
device or a Home Assistant object, and `read` when it only returns data. The
first cut reads the command's name: its last word that is in ACT_WORDS or
READ_WORDS decides. A name with no such word has no class, and the table is
not written until tables/commands-extra.json gives it one.

The side. A command of a module that the module table gives to the bridge is
the bridge's, and one of an engine module is the engine's. A file of command
handlers, and a split module, takes its side from `module_sides` in
commands-extra.json, by the subject of the file.

The fate, for a read. `topic`: the read has no field, so a view repeats it to
show state, and its data comes through a topic. `command`: the read takes a
field, or its name ends with a word of ON_REQUEST_WORDS. So it is a question
that a person asks, and it stays a command with its legacy name. `none`: no
panel file calls it. The fate is a first cut: the step that designs the topics
reads each `topic` read and settles its topic. An `act` command keeps its
legacy name, so it has no fate.

commands-extra.json overrides the class, the side or the fate of one command
where the rule is wrong, and each override says why.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TABLES = Path(__file__).resolve().with_name("tables")
ACT_WORDS = {
    "accept", "act", "activate", "add", "answer", "apply", "cancel", "claim", "clean", "clear", "command", "commit", "control",
    "correct", "create", "decline", "delete", "dismiss", "edit", "end", "forget", "import", "install", "join", "mark", "merge",
    "migrate", "nudge", "purge", "reanchor", "refile", "reject", "reload", "relearn", "remember", "remove", "replace", "reset",
    "restore", "resume", "retrain", "rollback", "save", "send", "set", "share", "signup", "sleep", "start", "stop", "suspend",
    "train", "undo", "unfollow", "unlink", "unmark", "unsuspend", "update", "upload", "use", "withdraw",
}
READ_WORDS = {
    "audit", "check", "diag", "discover", "estimate", "export", "findings", "get", "health", "held", "here", "info", "list",
    "names", "plans", "preview", "profiles", "query", "readings", "results", "search", "stats", "status", "suggest", "urls",
    "validate",
}
# A read whose name ends with one of these words runs work when a person asks, so no view repeats it.
ON_REQUEST_WORDS = {"audit", "check", "diag", "discover", "export", "preview", "query", "search", "suggest", "validate"}
SIDES = ("engine", "bridge")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def class_of(command_type: str) -> str | None:
    """`act` or `read` from the last word of the name that is in one of the two lists, or None."""
    for word in reversed(command_type.split("/", 1)[1].split("_")):
        if word in ACT_WORDS:
            return "act"
        if word in READ_WORDS:
            return "read"
    return None


def classify(command: dict, module_side: str | None, hand_side: str | None, override: dict | None) -> dict:
    """One command's row. A missing class or side stays None, and `build_table` reports it."""
    override = override or {}
    kind = override.get("class") or class_of(command["type"])
    if module_side in SIDES:
        side, side_basis = module_side, "module table"
    else:
        side, side_basis = hand_side, "subject of the file"
    if "side" in override:
        side, side_basis = override["side"], "override"
    fate = None
    if kind == "read":
        on_request = command["type"].rsplit("_", 1)[-1] in ON_REQUEST_WORDS
        fate = "none" if not command["panel_files"] else "command" if command["fields"] or on_request else "topic"
        fate = override.get("fate", fate)
    row = {"type": command["type"], "module": command["module"], "class": kind, "side": side, "side_basis": side_basis,
           "admin": command["admin"] or "never", "fields": len(command["fields"])}
    if fate:
        row["fate"] = fate
    if override:
        row["why"] = override["why"]
    return row


def build_table(commands: list[dict], module_sides: dict[str, str], extra: dict) -> tuple[dict, list[str]]:
    """The table, and each fault that stops it: a command with no class or no side, and an override of no command."""
    rows, faults = [], []
    types = {c["type"] for c in commands}
    for name in sorted(set(extra["overrides"]) - types):
        faults.append(f"{name}: an override of a command that the source does not hold")
    for command in sorted(commands, key=lambda c: c["type"]):
        row = classify(command, module_sides.get(command["module"]), extra["module_sides"].get(command["module"]),
                       extra["overrides"].get(command["type"]))
        if row["class"] not in ("read", "act"):
            faults.append(f"{row['type']}: no class. Its name holds no word of ACT_WORDS or READ_WORDS")
        if row["side"] not in SIDES:
            faults.append(f"{row['type']}: no side. The module {row['module']} has none in the module table or in module_sides")
        rows.append(row)
    counts = {f"{side} {kind}": sum(1 for r in rows if r["side"] == side and r["class"] == kind) for side in SIDES for kind in ("read", "act")}
    fates = {fate: sum(1 for r in rows if r.get("fate") == fate) for fate in ("topic", "command", "none")}
    return {"counts": counts, "fates": fates, "commands": rows}, faults


def table_from_source() -> tuple[dict, list[str]]:
    reference = _load("parity_inventory_for_commands", ROOT / "tools" / "parity" / "inventory.py").build()
    modules = json.loads((TABLES / "modules.json").read_text(encoding="utf-8"))["modules"]
    module_sides = {Path(row["file"]).name: row["side"] for row in modules.values()}
    extra = json.loads((TABLES / "commands-extra.json").read_text(encoding="utf-8"))
    return build_table(reference["commands"], module_sides, extra)


def render(table: dict) -> str:
    return json.dumps(table, indent=1, sort_keys=True) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--check", type=Path)
    args = parser.parse_args(argv)
    table, faults = table_from_source()
    for fault in faults:
        print(f"FAULT {fault}")
    if faults:
        print(f"no table written: {len(faults)} faults. Give each command its class or its side in tables/commands-extra.json")
        return 1
    text = render(table)
    counts = ", ".join(f"{n} {name}" for name, n in {**table["counts"], **table["fates"]}.items())
    if args.check:
        if not args.check.exists() or args.check.read_text(encoding="utf-8") != text:
            print(f"FAIL: {args.check} is out of date. Run: python tools/conversion/command_table.py --out {args.check}")
            return 1
        print(f"PASS: {args.check} is current: {len(table['commands'])} commands, {counts}")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {args.out}: {len(table['commands'])} commands, {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
