#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The settings table: the owner and the kind of each legacy settings key (CONVERSION_PLAN.md, sections 4 and 8).

    python tools/conversion/settings_table.py --out FILE     write the table as JSON
    python tools/conversion/settings_table.py --check FILE   change nothing; exit 1 if the file is out of date

The legacy settings file is split key by key. The rule for the owner:

    bridge   each Python module that reads the key stays in the bridge, or the key is a licence key:
             its name holds `license` or `licence` at any place, as `forensics_license_key` does
    engine   every other key: a module that moves into the engine reads it, a file of command handlers
             reads it, or no Python module reads it

The engine's `settings` topic gives the bridge each engine-owned key, and the
engine never reads the bridge's store. So a key that both sides read goes to
the engine. Two groups of modules are no readers. The first touches every key:
the defaults, the save command and the factory reset. The second reads many
keys only to report what a home uses: the usage report, the add-on report
and the trial notice.

The rule for the kind:

    choice   the key has a default, and the save command accepts it
    state    every other key: the product writes it, or it has no default

tables/settings-extra.json adds each stored key that the inventory does not
hold, and it overrides the rule for one key where the rule is wrong.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TABLES = Path(__file__).resolve().with_name("tables")
PLUMBING = {"settings_store.py", "ws_settings.py", "ws_factory_reset.py"}
# The usage report and the trial notice read many keys only to report what a home uses. They own none of them.
REPORTERS = {"telemetry.py", "addon_report.py", "trial_end.py"}
LICENCE_WORDS = ("license", "licence")
ENGINE_SIDES = {"engine", "split"}


def is_licence_key(key: str) -> bool:
    """True for a key whose name holds a licence word at any place. The licence key itself is `forensics_license_key`."""
    return any(word in key.lower() for word in LICENCE_WORDS)


def _inventory():
    spec = importlib.util.spec_from_file_location("parity_inventory_for_settings", ROOT / "tools" / "parity" / "inventory.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def classify(setting: dict, sides: dict[str, str]) -> dict:
    """One key's row, from the inventory's entry and the side of each module that reads the key."""
    readers = sorted(Path(f).name for f in setting["python_files"] if Path(f).name not in PLUMBING | REPORTERS)
    by_side = {name: sides.get(name, "unknown") for name in readers}
    live = {side for side in by_side.values() if side != "retire"}
    if is_licence_key(setting["key"]):
        owner, basis = "bridge", "licence key"
    elif not live:
        owner, basis = "engine", "no reader"
    elif live <= {"bridge"}:
        owner, basis = "bridge", "bridge readers only"
    else:
        owner, basis = "engine", "an engine reader" if live & ENGINE_SIDES else "a command file reads it"
    kind = "choice" if setting["has_default"] and setting["in_schema"] else "state"
    return {"key": setting["key"], "owner": owner, "kind": kind, "basis": basis, "readers": by_side}


def build_table(settings: list[dict], sides: dict[str, str], extra: dict) -> dict:
    rows = {s["key"]: classify(s, sides) for s in settings}
    for key, change in extra["overrides"].items():
        rows[key].update({k: change[k] for k in ("owner", "kind") if k in change})
        rows[key]["basis"] = f"override: {change['why']}"
    for entry in extra["extra"]:
        rows[entry["key"]] = {"key": entry["key"], "owner": entry["owner"], "kind": entry["kind"], "basis": f"extra: {entry['why']}",
                              "readers": {}}
    ordered = [rows[k] for k in sorted(rows)]
    counts = {f"{owner} {kind}": sum(1 for r in ordered if r["owner"] == owner and r["kind"] == kind)
              for owner in ("engine", "bridge") for kind in ("choice", "state")}
    return {"counts": counts, "settings": ordered}


def table_from_source() -> dict:
    inv = _inventory().build()
    modules = json.loads((TABLES / "modules.json").read_text(encoding="utf-8"))["modules"]
    sides = {Path(row["file"]).name: row["side"] for row in modules.values()}
    extra = json.loads((TABLES / "settings-extra.json").read_text(encoding="utf-8"))
    return build_table(inv["settings"], sides, extra)


def render(table: dict) -> str:
    return json.dumps(table, indent=1, sort_keys=True) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--check", type=Path)
    args = parser.parse_args(argv)
    table = table_from_source()
    text = render(table)
    counts = ", ".join(f"{n} {name}" for name, n in table["counts"].items())
    if args.check:
        if not args.check.exists() or args.check.read_text(encoding="utf-8") != text:
            print(f"FAIL: {args.check} is out of date. Run: python tools/conversion/settings_table.py --out {args.check}")
            return 1
        print(f"PASS: {args.check} is current: {len(table['settings'])} keys, {counts}")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {args.out}: {len(table['settings'])} keys, {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
