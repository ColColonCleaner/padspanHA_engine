# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The tree's properties across files that no linter rule holds (CONVERSION_PLAN.md, section 2).

This check reads the source files and the tables of the tree. It is no test: it
proves no function of the product, and no test count holds it. A property that
one file shows alone belongs to the linter (pyproject.toml).

Each part holds one property:

    moved-table        the tables name the count of pure engine modules that moved, and each module that moved with
                       its importer
    moved-place        each moved module is in the engine package and no longer in the integration's folder
    one-place          a legacy module is in one place only. A module with the side `split` or `command` can have a
                       file on each side, and then no name is in both files. No engine module names a hass object
    import-files       each relative import of an engine module names a file of the engine package, also an import
                       inside a function
    import-names       each name that an engine module imports from another is in that module's file
    module-attributes  each attribute that an engine module reads of another engine module is in that module's file
    moved-hass         no moved module takes or names a hass object
    quiet-sites        the site names of the quietly handled errors are the ones that quiet_errors.py lists, and each
                       handler has its own
    number-keys        the engine's number keys of the settings are the legacy tuple without the bridge's keys, and the
                       schema of the command settings_set reads each one as a number
    engine-folder      the engine's folder holds the package and the launcher alone, and the name tables are in the
                       package's data folder alone
    module-table       modules.json has one row for each module of closure.json, with its class, its file, a side and
                       what it needs before it can move
    store-table        stores.json has one row for each stored name of the starting commit, with an owner and a form
                       that fit each other
    command-tables     the rows of the legacy commands and of the added commands are whole, and the engine serves only
                       commands of its own side, each added one among them
    topic-table        each read with the fate `topic` is in one topic, no member's stream holds a field of an
                       administrator, and the engine serves each topic of its side by the table's access rule
    settings-table     settings.json holds each key once, each extra key too, and gives each licence key to the bridge
    settings-defaults  the engine's defaults and the bridge's are apart by the owner in settings.json, and together they
                       are the defaults of the starting commit with no value changed
    command-schemas    each websocket command of the integration keeps the schema of the starting commit
    checks-list        checks.json is whole and names each test file of the conversion and of the parity tools

The parts quiet-sites, number-keys, command-tables, topic-table and
settings-defaults import modules of the tree's engine package in an
interpreter of their own, for the value of a list and for the rule that gives a
key to the bridge.

The parts store-table, settings-defaults and command-schemas read the legacy
build from the worktree of the starting commit, which tools/conversion/legacy.py
finds beside the tree. Without that worktree each of them gives one fault with
the command that makes it. A place in that worktree starts with
`starting-commit/`.

A fault is one line with the part, the file and the line. The last line gives
the count of what each part examined. A part that examined nothing is a fault.

    python tools/conversion/static_checks.py --check          the script's own repository
    python tools/conversion/static_checks.py --check <root>   another tree
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import os
import subprocess
import symtable
import sys
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = "tools/conversion/static_checks.py"
EACH_SIDE = "modules-on-each-side.json"
WAITING = "imports-waiting.json"
COMMANDS, ADDED, OVERRIDES = "commands.json", "commands-added.json", "commands-extra.json"
MODULES, STORES, TOPICS = "modules.json", "stores.json", "topics.json"
SETTINGS, EXTRA_SETTINGS = "settings.json", "settings-extra.json"


def load(name: str, path: Path) -> ModuleType:
    """Another tool of this repository as a module."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


legacy_build = load("conversion_legacy_for_static_checks", Path(__file__).resolve().with_name("legacy.py"))


class SiteTables(NamedTuple):
    """The site names that stand twice in the source, or in no file, until Phase 3."""

    in_the_two_setups: frozenset[str]
    kept_whole: dict[str, list[str]]
    waits_for_the_bridges_feed: frozenset[str]


THE_TWO_SETUPS = ["__init__.py", "engine/padspan_engine/start.py"]
SITE_TABLES = SiteTables(
    # The engine's start (start.py) does what the legacy setup did for the stores and the feed, and its handlers keep
    # the legacy site names. The integration's `__init__.py` keeps the legacy setup until Phase 3 writes the bridge's
    # setup, so each of these sites stands once in each of the two files until then.
    in_the_two_setups=frozenset({
        "setup:auto_points", "setup:feeds_bluetooth", "setup:init_model", "setup:room_walk_default", "setup:unload_capture"}),
    # An engine command keeps the site names of its legacy handler's body. The legacy file keeps that body whole until
    # Phase 3 writes the bridge's part of the handler, so each of these sites stands once in each of its two files
    # until then. A row leaves this table when its legacy body is cut to the bridge's part.
    kept_whole={
        "bright_import:import": ["bright_import.py", "engine/padspan_engine/bright_import.py"],
        **{f"ws_settings:{site}": ["engine/padspan_engine/ws_settings.py", "ws_settings.py"] for site in (
            "set_excluded_scanners", "set_follow_auto_label", "set_followed_ble", "set_followed_old",
            "set_followed_removed", "set_positioning_algorithm", "strip_ignored")},
        # The Tasmota feed asks for a device's list in its engine form through the request `tasmota_list_request`, and
        # the legacy class keeps its own form with the MQTT publish until Phase 3 writes the bridge's handler of that
        # request.
        "tasmota_ble:maybe_request": ["engine/padspan_engine/tasmota_ble.py", "tasmota_ble.py"],
        # The topic `people` keeps the site of the slim copy in the legacy read `live_snapshot`, which a topic replaces
        # in Phase 3.
        "snapshot:ws_slim": ["engine/padspan_engine/topics.py", "snapshot_builder.py"],
    },
    # Six sites of the legacy build have no handler now. Each one stood in legacy code that read Home Assistant's
    # Bluetooth API or its config entries: the receiver's ESPHome version and the callback registration of
    # `bluetooth_live.py`, and the status of `private_ble_resolver.py`. The engine's part of each module takes that
    # data from the bridge's inputs. Phase 3 writes the bridge's feed: each site then has a handler again, or it
    # leaves SITES and this table.
    waits_for_the_bridges_feed=frozenset({
        "ble:esphome_version_entries", "ble:esphome_version_manager", "ble:register_cb", "ble:setup_callbacks",
        "resolver:status_mobile_app", "resolver:status_private_ble"}),
)

READ_SITES = """
import json
from padspan_engine import quiet_errors as q
print(json.dumps({"sites": sorted(q.SITES), "max": q.MAX_SITES, "reserved": [q.OVERFLOW, q.REPORT_MORE]}))
"""
READ_NUMBER_KEYS = """
import json, sys
from padspan_engine import ws_settings
from padspan_engine.storage.importer import belongs_to_the_bridge
legacy, named = json.loads(sys.argv[1]), json.loads(sys.argv[2])
print(json.dumps({"engine": list(ws_settings._NUMBER_KEYS), "expected": [k for k in legacy if not belongs_to_the_bridge(k)],
                  "bridge": [k for k in named if belongs_to_the_bridge(k)]}))
"""
READ_COMMANDS = """
import json
from padspan_engine import commands
print(json.dumps({"served": sorted(commands.COMMANDS), "reads": sorted(commands.READS)}))
"""
READ_TOPICS = """
import json
from padspan_engine import topics as t
print(json.dumps({"served": sorted(t.TOPICS), "not_yet": sorted(t.NOT_YET), "administrator_only": sorted(t.ADMINISTRATOR_ONLY),
                  "by_role": sorted(t.BY_ROLE), "prepared": sorted(t.PREPARE), "shared": dict(t.SHARED_STATE)}))
"""
READ_DEFAULTS = """
import json
from padspan_engine import settings_store
from padspan_engine.storage.tables_generated import BRIDGE_SETTINGS
print(json.dumps({"engine": list(settings_store.DEFAULT_SETTINGS), "bridge": sorted(BRIDGE_SETTINGS)}))
"""

# Four number keys of the engine whose text "nan" the schema of settings_set hands to the handler, so the handler has
# to refuse it. The two forms of a validator that hand the text over: as a float, and as the text itself.
NAN_REACHES_THE_HANDLER = ("room_change_delay_s", "kalman_q", "atlas_3d_home_idle_s", "occupancy_dwell_min")
HANDS_NAN_OVER = ("vol.Coerce(float)", "vol.Any(vol.Coerce(float), None)", "vol.Any(int, float, str, None)")

ENGINE_FOLDER = ("padspan_engine", "run_padspan_engine.py")
NAME_TABLES = ("bt_companies.tsv", "bt_members.tsv", "mac_makers.bin")

# The forms that a store can take, by its owner.
FORMS_OF_AN_OWNER = {"engine": ("tables", "json_row", "files"), "bridge": ("ha_store", "files"), "split": ("tables",), "none": ("none",)}
STORE_BASES = ("plan", "rows", "module", "name")
STORE_KINDS = ("store", "helper", "folder", "title", "per_device")
SPLIT_STORE = "padspan_ha.settings"
SIGN_IN_STORE = "padspan_ha.vacuum_auth"

ACCESS_RULES = ("never", "always", "with Enhanced security")
FIELD_KINDS = ("integer", "number", "text", "boolean", "object", "list")
# Two commands with no screen that the owner of the product kept as acts.
KEPT_ACTS = ("padspan_ha/lost_and_found_forget", "padspan_ha/subzone_from_piece")
# The command that returns the licence key. It stays a command of the bridge and never becomes a topic.
LICENCE_COMMAND = "padspan_ha/forensics_license_reveal"
# Each command that the conversion adds, with its sender. A person reads a new row before its name comes here.
ADDED_COMMANDS = {
    "padspan_ha/calibration_points": "client",
    "padspan_ha/house3d_person_removed": "bridge",
    "padspan_ha/house3d_person_renamed": "bridge",
    "padspan_ha/area_renamed": "bridge",
    "padspan_ha/house3d_models_import": "bridge",
}
RENAME_COMMAND = "padspan_ha/area_renamed"
IMPORT_COMMAND = "padspan_ha/house3d_models_import"

# The topics that the plan names first.
FIRST_TOPICS = ("status", "devices", "maps", "calibration", "house3d", "settings")
# What the row of a topic holds, where a function of the engine or a client rests on it.
TOPIC_ROWS = {
    "status": {"access": "each role", "streams": {"each role": ["entries"]}},
    "people": {"side": "engine", "access": "each role"},
    "receivers": {"side": "engine", "access": "each role"},
    "map": {"side": "engine", "access": "each role", "parameter": "id"},
    "movement": {"parameter": "device"},
    "house3d": {"side": "engine", "access": "each role",
                "streams": {"each role": ["counts", "data", "enabled", "models", "scan_pieces", "writable"]}},
    "alerts": {"side": "bridge"},
}
# The fields of a read that no stream of its topic holds, by the part of the row that names them.
FIELDS_APART = (
    ("calibration", "by a command", "padspan_ha/calibration_get", ["points"]),
    ("house3d", "by the bridge", "padspan_ha/house3d_get", ["robot_map", "robot_pieces"]),
)
# A topic that replaces no read, with the read that its state comes from. Any user may call each of these reads.
FROM_A_READ = {"people": "padspan_ha/live_snapshot", "receivers": "padspan_ha/live_snapshot", "map": "padspan_ha/maps_list"}
# A topic whose state comes from the state of another topic, and a topic whose function reads its store itself.
SHARED_WITH = {"people": "devices", "receivers": "devices"}
READS_ITS_STORE = ("map",)

LICENCE_WORDS = ("license", "licence")
# The licence key, its end, the hash that locks the usage report to it, and the hashes of the refused keys.
LICENCE_KEYS = ("forensics_license_key", "forensics_license_expires", "report_locked_key", "license_refused_keys")


class PartError(Exception):
    """A part cannot read what it needs."""


class Result(NamedTuple):
    """The faults of one part, and the count of each thing that it examined. The first count is never 0 in a sound tree."""

    faults: list[str]
    examined: dict[str, int]


class Tree:
    """One tree of the repository: its folders, its tables and its parsed files."""

    def __init__(self, root: Path, site_tables: SiteTables = SITE_TABLES) -> None:
        self.root = root.resolve()
        self.site_tables = site_tables
        self.legacy = self.root / "custom_components" / "padspan_ha"
        self.engine = self.legacy / "engine"
        self.package = self.engine / "padspan_engine"
        self.tables = self.root / "tools" / "conversion" / "tables"
        self._worktree = legacy_build.find(default=self.root.parent / legacy_build.DEFAULT.name)
        self._parsed: dict[Path, ast.Module] = {}
        self._bound: dict[Path, set[str]] = {}

    def starting_commit(self) -> Path:
        """The integration's folder in the worktree of the starting commit. A part that needs an absent one has one fault."""
        if self._worktree is None:
            raise PartError("tools/conversion/legacy.py, line 1: no worktree of the starting commit. From the repository's root, "
                            f"run: {legacy_build.HOW}")
        return self._worktree / "custom_components" / "padspan_ha"

    def at(self, path: Path, line: int = 1) -> str:
        """The place of a fault: the file from the tree's root or from the starting commit's, and the line."""
        if self._worktree is not None and not path.is_relative_to(self.root):
            return f"starting-commit/{path.relative_to(self._worktree).as_posix()}, line {line}"
        return f"{path.relative_to(self.root).as_posix()}, line {line}"

    def table(self, name: str) -> dict:
        return json.loads((self.tables / name).read_text(encoding="utf-8"))

    def at_table(self, name: str, *needles: str) -> str:
        """The place in a table of the last text, where each text is searched for after the one before it."""
        return self.at(self.tables / name, line_of(self.tables / name, *needles))

    def parse(self, path: Path) -> ast.Module:
        if path not in self._parsed:
            self._parsed[path] = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        return self._parsed[path]

    def bound(self, path: Path) -> set[str]:
        """Each name that the file binds at its top level."""
        if path not in self._bound:
            table = symtable.symtable(path.read_text(encoding="utf-8"), str(path), "exec")
            self._bound[path] = {s.get_name() for s in table.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}
        return self._bound[path]

    def package_files(self) -> list[Path]:
        return sorted(self.package.rglob("*.py"))

    def python_files(self) -> list[Path]:
        """Each Python file of the product: the integration's own files and each file under its `engine` folder."""
        return sorted(p for p in self.legacy.rglob("*.py") if "__pycache__" not in p.parts)

    def moved(self) -> list[str]:
        """Each pure module of the engine's side, and each module that moved with its importer."""
        closure = self.table("closure.json")["modules"]
        sides = self.table("modules.json")["modules"]
        pure = [name for name, row in closure.items() if row["class"] == "pure" and sides[name]["side"] == "engine"]
        return sorted([*pure, *self.table(EACH_SIDE)["moved_with_its_importer"]["modules"]])

    def run(self, code: str, *args: str) -> dict:
        """The JSON that the code prints in an interpreter of its own with the tree's engine package on its path."""
        done = subprocess.run([sys.executable, "-B", "-c", code, *args], cwd=self.engine, capture_output=True, text=True,
                              encoding="utf-8", timeout=120, check=False, env={**os.environ, "PYTHONPATH": str(self.engine)})
        if done.returncode != 0:
            last = (done.stderr.strip().splitlines() or ["no error text"])[-1]
            raise PartError(f"{self.at(self.package / '__init__.py')}: an import of the engine package failed: {last}")
        return json.loads(done.stdout)


def line_of(path: Path, *needles: str) -> int:
    """The line of the last text, where each text is searched for after the one before it. 1 when one is absent."""
    text = path.read_text(encoding="utf-8")
    place = -1
    for needle in needles:
        place = text.find(needle, place + 1)
        if place < 0:
            return 1
    return text.count("\n", 0, place) + 1


def site_line(path: Path, site: str) -> int:
    """The line of quiet_errors.py that lists the site alone. 1 when no line does."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return lines.index(site) + 1 if site in lines else 1


def base_of(tree: Tree, path: Path, level: int) -> list[str]:
    """The folder that a relative import of the file starts from, as parts from the engine package."""
    base = list(path.relative_to(tree.package).parts[:-1])
    return base[:len(base) - (level - 1)] if level > 1 else base


def relative_imports(tree: Tree, path: Path) -> Iterator[ast.ImportFrom]:
    """Each relative import of the file, at any depth."""
    for node in ast.walk(tree.parse(path)):
        if isinstance(node, ast.ImportFrom) and node.level > 0:
            yield node


def hass_names(module: ast.Module) -> list[tuple[int, str]]:
    """Each place where the file names a hass object: the line, and what stands there."""
    found = [(node.lineno, "a parameter named hass" if isinstance(node, ast.arg) else "the name hass") for node in ast.walk(module)
             if (isinstance(node, ast.arg) and node.arg == "hass") or (isinstance(node, ast.Name) and node.id == "hass")]
    return sorted(found)


def defined(module: ast.Module) -> dict[str, int]:
    """Each function, class and value at the top level of a file, with its line."""
    found: dict[str, int] = {}
    for node in module.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            found.setdefault(node.name, node.lineno)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            for name in ast.walk(node):
                if isinstance(name, ast.Name) and isinstance(name.ctx, ast.Store):
                    found.setdefault(name.id, name.lineno)
    return found


def moved_table(tree: Tree) -> Result:
    faults: list[str] = []
    table, path = tree.table(EACH_SIDE), tree.tables / EACH_SIDE
    moved, row = tree.moved(), table["moved"]
    if len(moved) != row["count"]:
        faults.append(f"{tree.at(path, line_of(path, '"moved"', '"count"'))}: the tables name {len(moved)} moved modules, not {row['count']}")
    for name in sorted(set(row["among"]) - set(moved)):
        faults.append(f"{tree.at(path, line_of(path, '"moved"', '"among"', f'"{name}"'))}: {name} is not among the moved modules")
    sides_path = tree.tables / "modules.json"
    sides = tree.table("modules.json")["modules"]
    for name, importer in table["moved_with_its_importer"]["modules"].items():
        if sides[name]["side"] != "engine" or sides[name]["closure"] != "hass_object":
            faults.append(f"{tree.at(sides_path, line_of(sides_path, f'"{name}": {{'))}: {name} moved with its importer, so its side is "
                          "engine and its closure hass_object")
        source = tree.package / f"{importer}.py"
        if f"from . import {name}" not in source.read_text(encoding="utf-8"):
            faults.append(f"{tree.at(source)}: the file does not import {name}, which moved with it")
    return Result(faults, {"moved modules": len(moved)})


def moved_place(tree: Tree) -> Result:
    faults: list[str] = []
    moved, sides_path = tree.moved(), tree.tables / "modules.json"
    for name in moved:
        if not (tree.package / f"{name}.py").is_file():
            faults.append(f"{tree.at(sides_path, line_of(sides_path, f'"{name}": {{'))}: {name}.py is not in the engine package")
        if (tree.legacy / f"{name}.py").exists():
            faults.append(f"{tree.at(tree.legacy / f'{name}.py')}: {name}.py is still in the integration's folder")
    return Result(faults, {"moved modules": len(moved)})


def one_place(tree: Tree) -> Result:
    faults: list[str] = []
    table, path = tree.table(EACH_SIDE), tree.tables / EACH_SIDE
    legacy = set(tree.table("closure.json")["modules"])
    sides = tree.table("modules.json")["modules"]
    named = {key: table[key]["modules"] for key in ("one_gate_on_each_side", "one_form_on_each_side_until_phase_3")}
    # Each package has its own `__init__.py`: the engine's is no form of the integration's.
    in_engine = sorted(p.stem for p in tree.package.glob("*.py") if p.stem in legacy and p.stem != "__init__")
    least = table["in_engine"]
    if len(in_engine) < least["least"]:
        faults.append(f"{tree.at(path, line_of(path, '"in_engine"', '"least"'))}: the engine package holds {len(in_engine)} legacy modules, "
                      f"fewer than {least['least']}")
    for name in sorted(set(least["among"]) - set(in_engine)):
        faults.append(f"{tree.at(path, line_of(path, '"in_engine"', '"among"', f'"{name}"'))}: {name} is not in the engine package")
    in_both: list[str] = []
    for name in in_engine:
        engine_file, legacy_file = tree.package / f"{name}.py", tree.legacy / f"{name}.py"
        if legacy_file.exists():
            in_both.append(name)
            # A file of command handlers has the side `command`: the integration's file keeps each command's schema and
            # access rule for the bridge, and the engine's file holds the bodies of the commands of the engine's side
            # (CONVERSION_PLAN.md, section 6).
            if sides[name]["side"] not in ("split", "command"):
                faults.append(f"{tree.at(legacy_file)}: {name}.py is in the engine package and in the integration's folder, "
                              f"and its side is {sides[name]['side']}")
            here = defined(tree.parse(engine_file))
            # Each file has a logger of its own under the usual name. A logger is no rule and no data.
            shared = (set(defined(tree.parse(legacy_file))) & set(here)) - {"_LOGGER"}
            for key, modules in named.items():
                for gone in sorted(set(modules.get(name, [])) - shared):
                    faults.append(f"{tree.at(path, line_of(path, f'"{key}"', f'"{name}": [', f'"{gone}"'))}: {gone} of {name}.py is in the "
                                  f"table {key} and not in both files")
                shared -= set(modules.get(name, []))
            faults.extend(f"{tree.at(engine_file, here[both])}: {both} is in {name}.py of the engine package and of the integration's folder"
                          for both in sorted(shared))
        faults.extend(f"{tree.at(engine_file, line)}: {what}" for line, what in hass_names(tree.parse(engine_file)))
    for key, modules in named.items():
        faults.extend(f"{tree.at(path, line_of(path, f'"{key}"', f'"{name}": ['))}: the table {key} names {name}, which has no file on each side"
                      for name in sorted(set(modules) - set(in_both)))
    listed = table["on_each_side"]["modules"]
    faults.extend(f"{tree.at(tree.legacy / f'{name}.py')}: {name} has a file on each side and is not in the table on_each_side: read it"
                  for name in sorted(set(in_both) - set(listed)))
    faults.extend(f"{tree.at(path, line_of(path, '"on_each_side"', f'"{name}"'))}: {name} is in the table on_each_side and has no file on each side"
                  for name in sorted(set(listed) - set(in_both)))
    if set(listed) == set(in_both) and listed != in_both:
        faults.append(f"{tree.at(path, line_of(path, '"on_each_side"'))}: the table on_each_side does not hold each name once in the order of the names")
    return Result(faults, {"engine modules": len(in_engine), "modules on each side": len(in_both)})


def import_files(tree: Tree) -> Result:
    """An import inside a function of a module that has not moved fails only when the function runs.

    The table imports-waiting.json names each import that waits for its module, with the reason. A row goes when its
    module has moved."""
    faults: list[str] = []
    path = tree.tables / WAITING
    rows = tree.table(WAITING)["waiting"]
    waiting = {(row["module"], row["imports"]) for row in rows}
    missing: set[tuple[str, str]] = set()
    examined = 0
    for source in tree.package_files():
        module = source.relative_to(tree.package).with_suffix("").as_posix()
        for node in relative_imports(tree, source):
            up = base_of(tree, source, node.level)
            for target in [up + node.module.split(".")] if node.module else [up + [alias.name] for alias in node.names]:
                examined += 1
                file = tree.package.joinpath(*target)
                if file.with_suffix(".py").is_file() or (file / "__init__.py").is_file():
                    continue
                missing.add((module, ".".join(target)))
                if (module, ".".join(target)) not in waiting:
                    faults.append(f"{tree.at(source, node.lineno)}: the engine package holds no module {'.'.join(target)}")
    for row in rows:
        place = tree.at(path, line_of(path, f'"module": "{row["module"]}", "imports": "{row["imports"]}"'))
        if not row["why"].strip():
            faults.append(f"{place}: the row gives no reason")
        if (row["module"], row["imports"]) not in missing:
            faults.append(f"{place}: the import of {row['imports']} in {row['module']}.py waits no more")
    return Result(faults, {"imports": examined, "imports that wait": len(rows)})


def import_names(tree: Tree) -> Result:
    """The engine's file of a split module holds a part of the legacy names. An import of a name that stayed with the
    bridge finds the file and not the name, so it fails only when its line runs."""
    faults: list[str] = []
    examined = 0
    for path in tree.package_files():
        for node in relative_imports(tree, path):
            if not node.module:
                continue
            target = tree.package.joinpath(*base_of(tree, path, node.level), *node.module.split("."))
            source = target.with_suffix(".py") if target.with_suffix(".py").is_file() else target / "__init__.py"
            if not source.is_file():
                continue                    # a module that the package does not hold: the part import-files names it
            names = tree.bound(source)
            for alias in node.names:
                examined += 1
                submodule = source.name == "__init__.py" and ((target / f"{alias.name}.py").is_file() or (target / alias.name).is_dir())
                if alias.name != "*" and alias.name not in names and not submodule:
                    faults.append(f"{tree.at(path, node.lineno)}: the engine's file of {node.module} does not hold {alias.name}")
    return Result(faults, {"imported names": examined})


def module_attributes(tree: Tree) -> Result:
    """A module that is imported whole is read as `alias.name`. Such a read of a name that the module lacks fails only
    when its line runs, and a try around it hides the failure."""
    faults: list[str] = []
    examined = 0
    for path in tree.package_files():
        module = tree.parse(path)
        # Each whole module of the package that the file imports, by the name that the file gives it. A name that the
        # file also assigns is left out: such a name can be another object at the read.
        modules: dict[str, Path] = {}
        for node in relative_imports(tree, path):
            for alias in node.names:
                source = tree.package.joinpath(*base_of(tree, path, node.level), *(node.module.split(".") if node.module else []),
                                               alias.name).with_suffix(".py")
                if source.is_file():
                    modules[alias.asname or alias.name] = source
        assigned = {target.id for node in ast.walk(module)
                    if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.For, ast.With, ast.NamedExpr))
                    for target in ast.walk(node) if isinstance(target, ast.Name) and isinstance(target.ctx, ast.Store)}
        assigned |= {arg.arg for node in ast.walk(module) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
                     for arg in [*node.args.args, *node.args.kwonlyargs, *node.args.posonlyargs]}
        for node in ast.walk(module):
            if not (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and isinstance(node.ctx, ast.Load)):
                continue
            source = modules.get(node.value.id)
            if source is None or node.value.id in assigned or node.attr.startswith("__"):
                continue
            examined += 1
            if node.attr not in tree.bound(source):
                faults.append(f"{tree.at(path, node.lineno)}: {source.name} does not hold {node.attr}, read as {node.value.id}.{node.attr}")
    return Result(faults, {"attribute reads": examined})


def moved_hass(tree: Tree) -> Result:
    moved = tree.moved()
    faults = [f"{tree.at(tree.package / f'{name}.py', line)}: {what}" for name in moved
              for line, what in hass_names(tree.parse(tree.package / f"{name}.py"))]
    return Result(faults, {"moved modules": len(moved)})


def site_of(node: ast.AST) -> ast.expr | None:
    """The site argument of a counting line, or None for any other node."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_quiet_error":
        return node.args[0] if node.args else ast.Constant(value=None)
    if (isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Subscript)
            and isinstance(node.target.value, ast.Name) and node.target.value.id == "_QUIET_COUNTS"):
        return node.target.slice
    return None


def quiet_sites(tree: Tree) -> Result:
    faults: list[str] = []
    tables = tree.site_tables
    listed_in = tree.package / "quiet_errors.py"
    script = SCRIPT
    places: dict[str, list[tuple[str, str]]] = {}   # site -> each file from the integration's folder, with the place
    lines = 0
    for path in tree.python_files():
        if path.name == "quiet_errors.py":
            continue
        for node in ast.walk(tree.parse(path)):
            site = site_of(node)
            if site is None:
                continue
            lines += 1
            if isinstance(site, ast.Constant) and isinstance(site.value, str):
                places.setdefault(site.value, []).append((path.relative_to(tree.legacy).as_posix(), tree.at(path, node.lineno)))
            else:
                faults.append(f"{tree.at(path, node.lineno)}: the site of the counting line is no fixed text")
    files_of = {site: sorted(file for file, _place in found) for site, found in places.items()}
    in_the_setups = {site for site, files in files_of.items() if files == THE_TWO_SETUPS}
    kept_whole = {site for site, files in tables.kept_whole.items() if files_of.get(site) == files}
    for site in sorted(in_the_setups - tables.in_the_two_setups):
        faults.append(f"{places[site][0][1]}: the site {site} is in the two setups and not in the table in_the_two_setups of {script}: read it")
    for site in sorted(tables.in_the_two_setups - in_the_setups):
        faults.append(f"{tree.at(listed_in, site_line(listed_in, site))}: the site {site} is in the table in_the_two_setups of {script} "
                      "and not once in each setup")
    for site in sorted(set(tables.kept_whole) - kept_whole):
        faults.append(f"{tree.at(listed_in, site_line(listed_in, site))}: the site {site} is in the table kept_whole of {script} "
                      f"and not once in each of {', '.join(tables.kept_whole[site])}")
    for site in sorted(set(places) - in_the_setups - kept_whole):
        faults.extend(f"{place}: the site {site} is used {len(places[site])} times, and each handler has its own"
                      for _file, place in places[site] if len(places[site]) > 1)
    read = tree.run(READ_SITES)
    sites = set(read["sites"])
    for site in sorted(set(places) - sites):
        faults.extend(f"{place}: the site {site} is not in SITES of quiet_errors.py" for _file, place in places[site])
    for site in sorted(tables.waits_for_the_bridges_feed & set(places)):
        faults.extend(f"{place}: a handler uses the site {site} again: take it out of the table waits_for_the_bridges_feed of {script}"
                      for _file, place in places[site])
    for site in sorted(sites - set(places) - tables.waits_for_the_bridges_feed):
        faults.append(f"{tree.at(listed_in, site_line(listed_in, site))}: no handler uses the site {site}: take it out of SITES")
    if len(sites) >= read["max"]:
        faults.append(f"{tree.at(listed_in, line_of(listed_in, 'MAX_SITES ='))}: SITES holds {len(sites)} names, and MAX_SITES is {read['max']}")
    faults.extend(f"{tree.at(listed_in, site_line(listed_in, site))}: SITES holds the reserved name {site}"
                  for site in read["reserved"] if site in sites)
    return Result(faults, {"counting lines": lines, "listed sites": len(sites)})


def settings_schema(tree: Tree, path: Path) -> dict[str, tuple[str, int]]:
    """Each key of the schema of the handler ws_settings_set, with its validator as text and its line."""
    for node in tree.parse(path).body:
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "ws_settings_set":
            for schema in schemas_of(node):
                return {key.args[0].value: (ast.unparse(value), key.lineno) for key, value in zip(schema.keys, schema.values)
                        if isinstance(key, ast.Call)}
    raise PartError(f"{tree.at(path)}: the file holds no schema of ws_settings_set")


def number_keys(tree: Tree) -> Result:
    """The text "nan" of a number key reaches the handler through the schema, so the engine refuses a number that is not
    finite for each key of its tuple. A key that the schema reads as no number has no place in the tuple."""
    faults: list[str] = []
    legacy_file, engine_file = tree.legacy / "ws_settings.py", tree.package / "ws_settings.py"
    legacy = next((node.value for node in tree.parse(legacy_file).body if isinstance(node, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == "_NUMBER_KEYS" for t in node.targets)), None)
    if legacy is None:
        raise PartError(f"{tree.at(legacy_file)}: the file holds no _NUMBER_KEYS")
    keys = ast.literal_eval(legacy)
    schema = settings_schema(tree, legacy_file)
    read = tree.run(READ_NUMBER_KEYS, json.dumps(keys), json.dumps(NAN_REACHES_THE_HANDLER))
    engine, expected = read["engine"], read["expected"]
    place = tree.at(engine_file, defined(tree.parse(engine_file)).get("_NUMBER_KEYS", 1))
    faults.extend(f"{place}: _NUMBER_KEYS lacks {key}, an engine key of the legacy tuple" for key in expected if key not in engine)
    faults.extend(f"{place}: _NUMBER_KEYS holds {key}, which is no engine key of the legacy tuple" for key in engine if key not in expected)
    if not faults and engine != expected:
        faults.append(f"{place}: _NUMBER_KEYS does not hold each key once in the legacy order")
    if len(engine) >= len(keys):
        faults.append(f"{place}: _NUMBER_KEYS holds {len(engine)} keys, not fewer than the {len(keys)} of the legacy tuple")
    faults.extend(f"{place}: _NUMBER_KEYS holds {key}, which the schema of ws_settings_set reads as no number" for key in engine
                  if not any(word in schema.get(key, ("", 1))[0] for word in ("int", "float")))
    for key in NAN_REACHES_THE_HANDLER:
        validator, line = schema.get(key, ("no validator", 1))
        if validator not in HANDS_NAN_OVER:
            faults.append(f'{tree.at(legacy_file, line)}: the schema of ws_settings_set does not hand the text "nan" of {key} over: {validator}')
        if key in read["bridge"]:
            faults.append(f"{tree.at(legacy_file, line)}: {key} belongs to the bridge, and it is a number key of the engine")
    return Result(faults, {"legacy keys": len(keys), "engine keys": len(engine)})


def engine_folder(tree: Tree) -> Result:
    faults: list[str] = []
    examined = 0
    for folder, wanted in ((tree.engine, ENGINE_FOLDER), (tree.package / "data", NAME_TABLES)):
        names = {p.name for p in folder.iterdir() if p.name != "__pycache__"} if folder.is_dir() else set()
        examined += len(names)
        faults.extend(f"{tree.at(folder)}: the folder does not hold {name}" for name in sorted(set(wanted) - names))
        faults.extend(f"{tree.at(folder / name)}: the folder holds {' and '.join(wanted)} and nothing else" for name in sorted(names - set(wanted)))
    if (tree.legacy / "data").exists():
        faults.append(f"{tree.at(tree.legacy / 'data')}: the name tables moved into the engine package with their module")
    return Result(faults, {"names": examined})


def module_table(tree: Tree) -> Result:
    faults: list[str] = []
    table, closure = tree.table(MODULES), tree.table("closure.json")["modules"]
    modules = table["modules"]
    faults.extend(f"{tree.at_table('closure.json', f'"{name}": {{')}: {MODULES} has no row for {name}" for name in sorted(set(closure) - set(modules)))
    for name, row in modules.items():
        place = tree.at_table(MODULES, f'"{name}": {{')
        if name not in closure:
            faults.append(f"{place}: closure.json does not hold {name}")
            continue
        side, kind = row["side"], row["closure"]
        if side not in table["sides"]:
            faults.append(f"{place}: the side of {name} is {side}, which is not in the table's list of sides")
        # The side of a handler comes from the command table. So its file has the side `command`, the side of its whole
        # subject, or no place in the rebuild.
        elif name.startswith("ws_") and side not in ("command", "split", "engine", "bridge", "retire"):
            faults.append(f"{place}: {name} is a file of command handlers, and its side is {side}")
        if kind != closure[name]["class"] or row["file"] != closure[name]["file"]:
            faults.append(f"{place}: the class or the file of {name} is not the one of closure.json")
        if side in ("engine", "split") and kind != "pure" and not row.get("needs", "").strip():
            faults.append(f"{place}: {name} goes to the engine and is not pure, and the row does not say what it needs")
        if "needs" in row and (kind == "pure" or side in ("bridge", "command", "retire")):
            faults.append(f"{place}: {name} needs no change before a move, and the row says what it needs")
    if not any(row["side"] == "command" for row in modules.values()):
        faults.append(f"{tree.at_table(MODULES, '"modules"')}: no module has the side command")
    return Result(faults, {"modules": len(modules)})


def store_table(tree: Tree) -> Result:
    """An owner is a design choice, so a person writes the table. The names come from the starting commit's source, as
    tools/parity/inventory.py reads them."""
    faults: list[str] = []
    inventory = load("parity_inventory_for_static_checks", ROOT / "tools" / "parity" / "inventory.py")
    folder = tree.starting_commit()
    stored = {row["key"]: row for row in inventory.stored_keys({str(p): tree.parse(p) for p in sorted(folder.glob("*.py"))})}
    table = tree.table(STORES)
    rows = table["stores"]
    times = Counter(row["name"] for row in rows)
    for name in sorted(set(stored) - set(times)):
        source = Path(stored[name]["modules"][0])
        faults.append(f"{tree.at(source, line_of(source, f'"{name}"'))}: {STORES} has no row for {name}")
    for name, count in times.items():
        if count > 1:
            faults.append(f"{tree.at_table(STORES, *[f'"name": "{name}"'] * 2)}: {name} has {count} rows")
        if name not in stored:
            faults.append(f"{tree.at_table(STORES, f'"name": "{name}"')}: no source file of the starting commit names {name}")
    for row in rows:
        name, owner = row["name"], row["owner"]
        place = tree.at_table(STORES, f'"name": "{name}"')
        if owner not in table["owners"] or row["form"] not in table["forms"]:
            faults.append(f"{place}: the owner or the form of {name} is not in the table's own lists")
        elif row["form"] not in FORMS_OF_AN_OWNER.get(owner, ()):
            faults.append(f"{place}: the form of {name} is {row['form']}, which does not fit the owner {owner}")
        if row["basis"] not in STORE_BASES or row["kind"] not in STORE_KINDS:
            faults.append(f"{place}: the basis or the kind of {name} is not one that {SCRIPT} knows")
        if not row["holds"].strip():
            faults.append(f"{place}: the row of {name} does not say what it holds")
        if name in stored and (row["kind"] == "store") != stored[name]["in_store_call"]:
            faults.append(f"{place}: the kind of {name} is {row['kind']}, and a Store call of the starting commit "
                          f"{'holds' if stored[name]['in_store_call'] else 'does not hold'} its name")
        if (owner == "split") != (name == SPLIT_STORE):
            faults.append(f"{place}: the owner of {name} is {owner}, and {SPLIT_STORE} is the one store that is split")
    if not any(row["name"] == SIGN_IN_STORE and row["owner"] == "bridge" for row in rows):
        faults.append(f"{tree.at_table(STORES, f'"name": "{SIGN_IN_STORE}"')}: {SIGN_IN_STORE} holds sign-in data, so its owner is the bridge")
    return Result(faults, {"stores": len(rows), "names of the starting commit": len(stored)})


def added_command_faults(row: dict) -> Iterator[str]:
    """What the row of an added command lacks. The command has no legacy handler, so its row holds the schema and the
    access rule for the bridge's handler. A command that only the bridge sends has no websocket handler and no access
    rule, and its row says what makes the bridge send it."""
    if (row["side"], row["fate"]) != ("engine", "command") or row["class"] not in ("read", "act"):
        yield "its side is engine, its fate is command, and its class is read or act"
    if row["sender"] == "client" and (row.get("admin") not in ACCESS_RULES or "when" in row):
        yield "a client sends it, so the row holds an access rule and no `when`"
    if row["sender"] == "bridge" and ("admin" in row or len(row.get("when", "").split()) < 5 or row["class"] != "act"):
        yield "the bridge sends it, so it is an act, and the row says when in five words or more and holds no access rule"
    if len(row["why"].split()) < 10 or not row["result"] or not row["module"].endswith(".py"):
        yield "the row holds a reason of ten words or more, a result and a module file"
    for name, field in row["fields"].items():
        if field["kind"] not in FIELD_KINDS or not isinstance(field["required"], bool) or not field["holds"]:
            yield f"the field {name} has a known kind, says whether it is required, and says what it holds"
        elif not field["required"] and "default" not in field:
            yield f"the field {name} is not required and has no default"
    if row["type"] == RENAME_COMMAND and set(row["fields"]) != {"old", "new"}:
        yield "its fields are old and new"
    if row["type"] == IMPORT_COMMAND:
        fields = row["fields"]
        if set(fields) != {"file", "library", "dry_run"} or fields["file"]["required"] is not True or fields["dry_run"].get("default") is not True:
            yield "its fields are file, library and dry_run, file is required, and dry_run is true by default"
        if row["module"] != "house3d_models.py" or "padspan_ha.models_import" not in row["when"]:
            yield "its module is house3d_models.py, and the action padspan_ha.models_import makes the bridge send it"


def command_tables(tree: Tree) -> Result:
    """After a command that is no read, the process makes the state of each open prepared topic again. So a read that
    the engine's list of reads lacks costs a pass for nothing, and an act in the list leaves a screen with old data."""
    faults: list[str] = []
    table, added = tree.table(COMMANDS), tree.table(ADDED)["commands"]
    rows = {row["type"]: row for row in table["commands"]}
    for name, count in Counter(row["type"] for row in table["commands"]).items():
        if count > 1:
            faults.append(f"{tree.at_table(COMMANDS, *[f'"type": "{name}"'] * 2)}: {name} has {count} rows")
    if sum(table["counts"].values()) != len(table["commands"]):
        faults.append(f"{tree.at_table(COMMANDS, '"counts"')}: the counts do not sum to the {len(table['commands'])} commands")
    for name, row in rows.items():
        if row["class"] not in ("read", "act") or row["side"] not in ("engine", "bridge"):
            faults.append(f"{tree.at_table(COMMANDS, f'"type": "{name}"')}: {name} has no class or no side")
        if ("fate" in row) != (row["class"] == "read"):
            faults.append(f"{tree.at_table(COMMANDS, f'"type": "{name}"')}: a read has a fate and an act has none, and {name} breaks that")
    for name in KEPT_ACTS:
        if rows.get(name, {}).get("class") != "act":
            faults.append(f"{tree.at_table(COMMANDS, f'"type": "{name}"')}: {name} is an act")
    licence = rows.get(LICENCE_COMMAND, {})
    if (licence.get("side"), licence.get("fate")) != ("bridge", "command"):
        faults.append(f"{tree.at_table(COMMANDS, f'"type": "{LICENCE_COMMAND}"')}: {LICENCE_COMMAND} gives the licence key, so it stays a "
                      "command of the bridge")
    for name, change in tree.table(OVERRIDES)["overrides"].items():
        if not change.get("why", "").strip() or not set(change) <= {"class", "side", "fate", "why"}:
            faults.append(f"{tree.at_table(OVERRIDES, '"overrides"', f'"{name}"')}: the override of {name} gives its reason, and a class, a "
                          "side or a fate")
    senders = [(row["type"], row["sender"]) for row in added]
    for name, sender in senders:
        if ADDED_COMMANDS.get(name) != sender:
            faults.append(f"{tree.at_table(ADDED, f'"type": "{name}"')}: {name} with the sender {sender} is not in ADDED_COMMANDS of {SCRIPT}: read it")
    faults.extend(f"{tree.at_table(ADDED, '"commands"')}: {name} is in ADDED_COMMANDS of {SCRIPT} and has no row"
                  for name in ADDED_COMMANDS if name not in dict(senders))
    if len(senders) > len(dict(senders)):
        faults.append(f"{tree.at_table(ADDED, '"commands"')}: a command has two rows")
    served = tree.run(READ_COMMANDS)
    for row in added:
        name, place = row["type"], tree.at_table(ADDED, f'"type": "{row["type"]}"')
        faults.extend(f"{place}: {name}: {what}" for what in added_command_faults(row))
        if name in rows:
            faults.append(f"{place}: {name} is a command of the legacy build, so the conversion does not add it")
        if name not in served["served"]:
            faults.append(f"{place}: the engine does not serve {name}")
    known = {**{row["type"]: row for row in added}, **rows}
    engine_file = tree.package / "commands.py"
    registry = tree.at(engine_file)
    reads_at = tree.at(engine_file, defined(tree.parse(engine_file)).get("READS", 1))
    for name in served["served"]:
        row = known.get(name)
        if row is None:
            faults.append(f"{registry}: the engine serves {name}, which is in neither command table")
        elif row["side"] != "engine" or row.get("fate") == "topic":
            faults.append(f"{registry}: the engine serves {name}, which the table gives to the bridge or to a topic")
        if row is not None and (row["class"] == "read") != (name in served["reads"]):
            faults.append(f"{reads_at}: the class of {name} is {row['class']}, and READS {'holds' if name in served['reads'] else 'lacks'} it")
    faults.extend(f"{reads_at}: READS holds {name}, which the engine does not serve" for name in served["reads"] if name not in served["served"])
    return Result(faults, {"served commands": len(served["served"]), "legacy commands": len(rows), "added commands": len(added)})


def topic_table(tree: Tree) -> Result:
    faults: list[str] = []
    table = tree.table(TOPICS)
    topics = table["topics"]
    commands = {row["type"]: row for row in tree.table(COMMANDS)["commands"]}

    def at(name: str, *needles: str) -> str:
        return tree.at_table(TOPICS, '"topics": {', f'"{name}": {{', *needles)

    if table["faults"]:
        faults.append(f"{tree.at_table(TOPICS, '"faults"')}: the table holds {len(table['faults'])} faults of its design")
    placed = Counter(kind for topic in topics.values() for kind in topic["reads"])
    wanted = {name for name, row in commands.items() if row.get("fate") == "topic"}
    faults.extend(f"{tree.at_table(COMMANDS, f'"type": "{name}"')}: {name} has the fate topic, and {placed[name]} topics hold it"
                  for name in sorted(wanted) if placed[name] != 1)
    for name, topic in topics.items():
        faults.extend(f"{at(name, f'"{kind}"')}: the topic {name} replaces {kind}, which has no fate topic in {COMMANDS}"
                      for kind in topic["reads"] if kind not in wanted)
        if topic["side"] not in ("engine", "bridge") or not topic["holds"]:
            faults.append(f"{at(name)}: the topic {name} has one side and says what it holds")
        if topic["access"] == "a stream for each role":
            members = {field for read in topic["reads"].values() if read["access"] == "never" for field in read["fields"]
                       if read.get("field_access", {}).get(field, "never") == "never"}
            if set(topic["streams"]["member"]) != members:
                faults.append(f"{at(name, '"member"')}: the member's stream of {name} differs from the fields that a member may read in: "
                              f"{', '.join(sorted(set(topic['streams']['member']) ^ members))}")
        for kind, read in topic.get("from", {}).items():
            if topic["reads"] or read["access"] != commands.get(kind, {}).get("admin"):
                faults.append(f"{at(name, '"from"')}: the state of {name} comes from {kind}, so it replaces no read and has that read's access rule")
    faults.extend(f"{tree.at_table(TOPICS, '"topics": {')}: the plan names the topic {name}, and the table lacks it"
                  for name in FIRST_TOPICS if name not in topics)
    for name, row in TOPIC_ROWS.items():
        faults.extend(f"{at(name)}: the {key} of the topic {name} is not {json.dumps(value)}" for key, value in row.items()
                      if topics.get(name, {}).get(key) != value)
    for name, key, kind, fields in FIELDS_APART:
        topic = topics.get(name, {})
        if topic.get(key, {}).get(kind, {}).get("fields") != fields:
            faults.append(f"{at(name)}: the topic {name} does not give {', '.join(fields)} of {kind} apart, {key}")
        for stream in topic.get("streams", {}).values():
            faults.extend(f"{at(name, '"streams"', f'"{field}"')}: a stream of {name} holds {field}, which goes {key}" for field in fields if field in stream)
    for name, kind in FROM_A_READ.items():
        if topics.get(name, {}).get("from", {}).get(kind, {}).get("access") != "never":
            faults.append(f"{at(name)}: the state of {name} comes from {kind}, which any user may call")

    served = tree.run(READ_TOPICS)
    engine_file = tree.package / "topics.py"
    lines = defined(tree.parse(engine_file))
    of_the_engine = {name for name, topic in topics.items() if topic["side"] == "engine"}
    faults.extend(f"{at(name)}: the engine does not serve {name}, a topic of its side" for name in sorted(of_the_engine - set(served["served"])))
    faults.extend(f"{tree.at(engine_file, lines.get('TOPICS', 1))}: the engine serves {name}, which is no topic of its side in {TOPICS}"
                  for name in served["served"] if name not in of_the_engine)
    faults.extend(f"{tree.at(engine_file, lines.get('NOT_YET', 1))}: NOT_YET names {name}, and the engine serves each topic of its side now"
                  for name in served["not_yet"])
    for name in served["served"]:
        alone, by_role = name in served["administrator_only"], name in served["by_role"]
        rule = "administrator only" if alone else "a stream for each role" if by_role else "each role"
        if alone and by_role or name in topics and topics[name]["access"] != rule:
            faults.append(f"{tree.at(engine_file, lines.get('BY_ROLE', 1))}: ADMINISTRATOR_ONLY and BY_ROLE give {name} another access rule than {TOPICS}")
    shared_at = tree.at(engine_file, lines.get("SHARED_STATE", 1))
    faults.extend(f"{shared_at}: SHARED_STATE does not give {name} the state of {other}" for name, other in SHARED_WITH.items()
                  if served["shared"].get(name) != other)
    faults.extend(f"{shared_at}: {name} reads its store itself, so it is not in PREPARE and not in SHARED_STATE" for name in READS_ITS_STORE
                  if name in served["prepared"] or name in served["shared"])
    return Result(faults, {"topics": len(topics), "served topics": len(served["served"])})


def settings_table(tree: Tree) -> Result:
    faults: list[str] = []
    table = tree.table(SETTINGS)
    owners = {row["key"]: row["owner"] for row in table["settings"]}
    for key, count in Counter(row["key"] for row in table["settings"]).items():
        if count > 1:
            faults.append(f"{tree.at_table(SETTINGS, *[f'"key": "{key}"'] * 2)}: {key} has {count} rows")
    if sum(table["counts"].values()) != len(table["settings"]):
        faults.append(f"{tree.at_table(SETTINGS, '"counts"')}: the counts do not sum to the {len(table['settings'])} keys")
    faults.extend(f"{tree.at_table(EXTRA_SETTINGS, f'"key": "{row["key"]}"')}: {SETTINGS} has no row for the extra key {row['key']}"
                  for row in tree.table(EXTRA_SETTINGS)["extra"] if row["key"] not in owners)
    licence = [key for key in owners if any(word in key for word in LICENCE_WORDS)]
    faults.extend(f"{tree.at_table(SETTINGS, f'"key": "{key}"')}: {key} belongs to the licence, so its owner is the bridge"
                  for key in sorted({*licence, *LICENCE_KEYS}) if owners.get(key) != "bridge")
    return Result(faults, {"keys": len(owners), "licence keys": len(licence)})


def defaults(tree: Tree, path: Path, name: str) -> dict[str, tuple[str, int]]:
    """Each key of a dict of defaults in a source file, with its value as source text and its line."""
    for node in tree.parse(path).body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name and isinstance(node.value, ast.Dict):
            return {key.value: (ast.unparse(value), key.lineno) for key, value in zip(node.value.keys, node.value.values)
                    if isinstance(key, ast.Constant)}
    raise PartError(f"{tree.at(path)}: the file holds no {name}")


def settings_defaults(tree: Tree) -> Result:
    faults: list[str] = []
    commit_file = tree.starting_commit() / "settings_store.py"
    engine_file, bridge_file = tree.package / "settings_store.py", tree.legacy / "settings_store.py"
    owners = {row["key"]: row["owner"] for row in tree.table(SETTINGS)["settings"]}
    then = defaults(tree, commit_file, "DEFAULT_SETTINGS")
    engine, bridge = defaults(tree, engine_file, "DEFAULT_SETTINGS"), defaults(tree, bridge_file, "BRIDGE_DEFAULT_SETTINGS")
    # The keys of the engine's dict come from its import, so a key that no literal holds is examined too.
    read = tree.run(READ_DEFAULTS)
    for owner, file, held, keys in (("engine", engine_file, engine, read["engine"]), ("bridge", bridge_file, bridge, list(bridge))):
        faults.extend(f"{tree.at(file, held.get(key, ('', 1))[1])}: the default of {key} is in the {owner}'s file, and its owner in {SETTINGS} "
                      f"is {owners.get(key, 'nobody')}" for key in keys if owners.get(key) != owner)
    for key in read["engine"]:
        place = tree.at(engine_file, engine.get(key, ("", 1))[1])
        if key in bridge:
            faults.append(f"{place}: {key} has a default on each side")
        if key in read["bridge"]:
            faults.append(f"{place}: {key} is in BRIDGE_SETTINGS of storage/tables_generated.py")
    now = {**{key: (*held, engine_file) for key, held in engine.items()}, **{key: (*held, bridge_file) for key, held in bridge.items()}}
    faults.extend(f"{tree.at(commit_file, line)}: neither side holds the default of {key}" for key, (_text, line) in then.items() if key not in now)
    for key, (text, line, file) in now.items():
        if key not in then:
            faults.append(f"{tree.at(file, line)}: the starting commit has no default of {key}")
        elif text != then[key][0]:
            faults.append(f"{tree.at(file, line)}: the default of {key} is {text}, and the starting commit has {then[key][0]}")
    return Result(faults, {"engine defaults": len(read["engine"]), "bridge defaults": len(bridge), "defaults of the starting commit": len(then)})


def imported_from(path: Path, node: ast.ImportFrom) -> Path | None:
    """The file of the integration's folder that a relative import names, or None for a package and for a file that is
    absent. A module that moved whole into the engine package keeps its name there, and an integration's file names it
    at its old place until the bridge's imports take their form in Phase 3. So an absent file is looked for in the
    engine package."""
    if not node.level or not node.module:
        return None
    base = path.parents[node.level - 1]
    parts = node.module.split(".")
    for target in (base.joinpath(*parts).with_suffix(".py"), base.joinpath("engine", "padspan_engine", *parts).with_suffix(".py")):
        if target.is_file():
            return target
    return None


def value_lines(tree: Tree, path: Path, name: str, seen: set[tuple[Path, str]]) -> list[str]:
    """The lines that a module-level name of a file adds to a schema's text: its value, and each name inside it."""
    if (path, name) in seen:
        return []
    seen.add((path, name))
    assigned: ast.expr | None = None
    source: tuple[Path, str] | None = None
    for node in tree.parse(path).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            assigned = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name and node.value is not None:
            assigned = node.value
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
            return [ast.unparse(node)]
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                target = imported_from(path, node)
                if (alias.asname or alias.name) == name and target is not None:
                    source = (target, alias.name)
    if assigned is not None:
        return [f"{name} = {ast.unparse(assigned)}", *name_lines(tree, path, assigned, seen)]
    if source is not None:
        lines = value_lines(tree, source[0], source[1], seen)
        return [line.replace(f"{source[1]} = ", f"{name} = ", 1) if i == 0 else line for i, line in enumerate(lines)]
    return []


def name_lines(tree: Tree, path: Path, node: ast.AST, seen: set[tuple[Path, str]]) -> list[str]:
    lines: list[str] = []
    for name in sorted({n.id for n in ast.walk(node) if isinstance(n, ast.Name)}):
        lines += value_lines(tree, path, name, seen)
    return lines


def schemas_of(node: ast.AST) -> Iterator[ast.expr]:
    """The schema of each websocket command that a function handles."""
    for decorator in getattr(node, "decorator_list", []):
        if isinstance(decorator, ast.Call) and ast.unparse(decorator.func).endswith("websocket_command") and decorator.args:
            yield decorator.args[0]


def schemas(tree: Tree, folder: Path) -> dict[str, tuple[str, str]]:
    """{the command's type: its schema's text and its place} for each websocket command in a file of the folder.

    A schema's text is the decorator's first argument as `ast.unparse` gives it, so the layout of the source does not
    count. Each entry of a dict has its own line, so a fault names only the entries that differ. A name inside a schema that its file assigns at module level adds its value's text, and so does a name inside
    that value. A name that the file imports from another file of the folder is read in that file, so a constant that
    moved into the engine package compares by its value. A function or a class adds its own text, and no name inside it.
    A name from outside the folder, such as `vol` or `str`, adds nothing. The engine package's files hold no such
    decorator, and a file of it is read only for a name that a schema imports."""
    out: dict[str, tuple[str, str]] = {}
    for path in sorted(folder.glob("*.py")):
        for node in ast.walk(tree.parse(path)):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for schema in schemas_of(node):
                kind = next((value.value for key, value in zip(getattr(schema, "keys", []), getattr(schema, "values", []))
                             if isinstance(key, ast.Constant) and key.value == "type" and isinstance(value, ast.Constant)), None)
                name = kind or f"{path.name}:{node.name}"
                if name in out:
                    raise PartError(f"{tree.at(path, schema.lineno)}: {name} has two handlers")
                entries = ([f"{ast.unparse(key)}: {ast.unparse(value)}" for key, value in zip(schema.keys, schema.values)]
                           if isinstance(schema, ast.Dict) and None not in schema.keys else [ast.unparse(schema)])
                out[name] = ("\n".join([*entries, *name_lines(tree, path, schema, set())]), tree.at(path, schema.lineno))
    return out


def command_schemas(tree: Tree) -> Result:
    """The handler of a command moves into the engine package, and its decorator stays in the integration's file: the
    bridge checks each message against the schema before it forwards the command. So a move does not change a schema."""
    faults: list[str] = []
    then, now = schemas(tree, tree.starting_commit()), schemas(tree, tree.legacy)
    for name, (text, place) in sorted(then.items()):
        if name not in now:
            faults.append(f"{place}: no file of the integration's folder holds the command {name}")
        elif now[name][0] != text:
            before, after = text.split("\n"), now[name][0].split("\n")
            faults.append(f"{now[name][1]}: the schema of {name} is not the one of the starting commit. "
                          f"Then: {' | '.join(line for line in before if line not in after) or 'nothing more'}. "
                          f"Now: {' | '.join(line for line in after if line not in before) or 'nothing more'}")
    faults.extend(f"{place}: the starting commit has no command {name}" for name, (_text, place) in sorted(now.items()) if name not in then)
    return Result(faults, {"commands": len(then)})


def checks_list(tree: Tree) -> Result:
    """A test file that the list does not name runs in no whole run and in no run of the workflow. A path of the list
    that does not exist ends run_checks.py before its first check, so this part does not look for one."""
    faults: list[str] = []
    path = tree.root / "tools" / "conversion" / "checks.json"
    checks = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(checks["phase"], int) or not checks["checks"]:
        faults.append(f"{tree.at(path)}: the list names the phase in work as a number and at least one check")
    faults.extend(f"{tree.at(path, line_of(path, *['"name"'] * number))}: check {number} of the list has a name, arguments and paths"
                  for number, check in enumerate(checks["checks"], 1) if not (check.get("name") and check.get("args") and check.get("paths")))
    if checks.get("legacy_worktree") is not True:
        faults.append(f"{tree.at(path, line_of(path, '"legacy_worktree"'))}: a check of the phase reads the starting commit, so legacy_worktree is true")
    listed = {name for check in checks["checks"] for name in check.get("paths", [])}
    found = sorted(p for pattern in ("test_conversion_*.py", "test_parity_*.py") for p in (tree.root / "tests").glob(pattern))
    faults.extend(f"{tree.at(p)}: checks.json does not name the test file" for p in found if p.relative_to(tree.root).as_posix() not in listed)
    return Result(faults, {"test files": len(found), "checks": len(checks["checks"])})


PARTS: dict[str, Callable[[Tree], Result]] = {
    "moved-table": moved_table,
    "moved-place": moved_place,
    "one-place": one_place,
    "import-files": import_files,
    "import-names": import_names,
    "module-attributes": module_attributes,
    "moved-hass": moved_hass,
    "quiet-sites": quiet_sites,
    "number-keys": number_keys,
    "engine-folder": engine_folder,
    "module-table": module_table,
    "store-table": store_table,
    "command-tables": command_tables,
    "topic-table": topic_table,
    "settings-table": settings_table,
    "settings-defaults": settings_defaults,
    "command-schemas": command_schemas,
    "checks-list": checks_list,
}


def run_part(name: str, tree: Tree) -> Result:
    """One part's result. A file that is absent or does not parse is a fault, and so is a part that examined nothing."""
    try:
        result = PARTS[name](tree)
    except PartError as err:
        return Result([str(err)], {})
    except SyntaxError as err:
        return Result([f"{tree.at(Path(err.filename), err.lineno or 1)}: the file does not parse: {err.msg}"], {})
    except OSError as err:
        return Result([f"{tree.at(Path(err.filename))}: the file cannot be read: {err.strerror}"], {})
    except (KeyError, ValueError) as err:
        return Result([f"tools/conversion/tables, line 1: the part cannot read its input: {type(err).__name__}: {err}"], {})
    if not next(iter(result.examined.values())):
        result.faults.append(f"{tree.at(tree.package)}: the part examined no {next(iter(result.examined))}")
    return result


def main(argv: list[str], site_tables: SiteTables = SITE_TABLES) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", required=True, help="read the tree and give each fault")
    parser.add_argument("root", nargs="?", type=Path, default=ROOT, help="the tree's root, without it the script's own repository")
    args = parser.parse_args(argv)
    tree = Tree(args.root, site_tables)
    counts, total = [], 0
    for name in PARTS:
        result = run_part(name, tree)
        for fault in result.faults:
            print(f"FAULT: {name}: {fault}")
        total += len(result.faults)
        counts.append(f"{name}: " + (", ".join(f"{count} {what}" for what, count in result.examined.items()) or "not examined"))
    print(f"{'FAIL' if total else 'PASS'}: {len(PARTS)} parts, {total} faults. Examined: {'; '.join(counts)}")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
