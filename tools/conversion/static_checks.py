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
    number-keys        the engine's number keys of the settings are the legacy tuple without the bridge's keys

The parts quiet-sites and number-keys import modules of the tree's engine
package in an interpreter of their own, for the value of a list and for the
rule that gives a key to the bridge.

A fault is one line with the part, the file and the line. The last line gives
the count of what each part examined. A part that examined nothing is a fault.

    python tools/conversion/static_checks.py --check          the script's own repository
    python tools/conversion/static_checks.py --check <root>   another tree
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import subprocess
import symtable
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
EACH_SIDE = "modules-on-each-side.json"
WAITING = "imports-waiting.json"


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
legacy = json.loads(sys.argv[1])
print(json.dumps({"engine": list(ws_settings._NUMBER_KEYS), "expected": [k for k in legacy if not belongs_to_the_bridge(k)]}))
"""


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
        self._parsed: dict[Path, ast.Module] = {}
        self._bound: dict[Path, set[str]] = {}

    def at(self, path: Path, line: int = 1) -> str:
        """The place of a fault: the file from the tree's root, and the line."""
        return f"{path.relative_to(self.root).as_posix()}, line {line}"

    def table(self, name: str) -> dict:
        return json.loads((self.tables / name).read_text(encoding="utf-8"))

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
    script = "tools/conversion/static_checks.py"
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


def number_keys(tree: Tree) -> Result:
    faults: list[str] = []
    legacy_file, engine_file = tree.legacy / "ws_settings.py", tree.package / "ws_settings.py"
    legacy = next((node.value for node in tree.parse(legacy_file).body if isinstance(node, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == "_NUMBER_KEYS" for t in node.targets)), None)
    if legacy is None:
        raise PartError(f"{tree.at(legacy_file)}: the file holds no _NUMBER_KEYS")
    keys = ast.literal_eval(legacy)
    read = tree.run(READ_NUMBER_KEYS, json.dumps(keys))
    engine, expected = read["engine"], read["expected"]
    place = tree.at(engine_file, defined(tree.parse(engine_file)).get("_NUMBER_KEYS", 1))
    faults.extend(f"{place}: _NUMBER_KEYS lacks {key}, an engine key of the legacy tuple" for key in expected if key not in engine)
    faults.extend(f"{place}: _NUMBER_KEYS holds {key}, which is no engine key of the legacy tuple" for key in engine if key not in expected)
    if not faults and engine != expected:
        faults.append(f"{place}: _NUMBER_KEYS does not hold each key once in the legacy order")
    if len(engine) >= len(keys):
        faults.append(f"{place}: _NUMBER_KEYS holds {len(engine)} keys, not fewer than the {len(keys)} of the legacy tuple")
    return Result(faults, {"legacy keys": len(keys), "engine keys": len(engine)})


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
