# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The legacy modules that moved into the engine package in Phase 1 (CONVERSION_PLAN.md, section 12).

The closure table names each module that imports no `homeassistant` module and
takes no `hass` object, and the module table gives each one its side. A module
with the class `pure` and the side `engine` sits in the engine package, and no
longer in the integration's folder.
"""
from __future__ import annotations

import ast
import json
import os
import subprocess
import symtable
import sys
from pathlib import Path

from tests.legacy_worktree import needs_legacy_worktree

REPO =Path(__file__).resolve().parents[2]
LEGACY_FOLDER = REPO / "custom_components" / "padspan_ha"
ENGINE = LEGACY_FOLDER / "engine"
PACKAGE = ENGINE / "padspan_engine"
TABLES = REPO / "tools" / "conversion" / "tables"
# A module that moved with a pure module that imports it. Its one function with a `hass` parameter went.
MOVED_WITH_ITS_IMPORTER = {"device_tables": "ble_enrichment"}
# A gate with one name on each side of a split module. The bridge's form works its answer out from the licence key
# in the bridge's own store. The engine's form reads the bridge's answer from the input `features`, because the
# engine holds no key. A moved line keeps its call, and a bridge module keeps its own.
ONE_GATE_ON_EACH_SIDE = {"licence": {"hass_tier", "hass_tier_at_least", "hass_addon_allowed", "hass_addon_gate"}}
# A name with one form on each side of a split module until Phase 3. The legacy file keeps the whole body of a
# handler until Phase 3 writes the bridge's part of that handler, and the body calls the legacy form. The engine's
# form reads the engine's own state. A row leaves this table when its legacy body is cut to the bridge's part.
# A feed over MQTT has its class on each side: the engine's class holds the cache, the handlers and the snapshot, and
# the legacy class takes it as its base and adds the subscription. Its row leaves when Phase 3 puts each message into
# the bridge's batch.
ONE_FORM_ON_EACH_SIDE_UNTIL_PHASE_3 = {"bright_import": {"_live", "_live_house3d", "async_import", "bright_files"},
                                       "espresense_mqtt": {"EspresenseMqtt"}, "tasmota_ble": {"TasmotaBle"},
                                       "ws_settings": {"_NUMBER_KEYS", "_addon_after", "_forested_home"}}

IMPORT_EACH = """
import importlib, json, sys
names = json.loads(sys.argv[1])
failed = {}
for name in names:
    try:
        importlib.import_module("padspan_engine." + name)
    except Exception as err:
        failed[name] = type(err).__name__ + ": " + str(err)
tops = sorted({m.split(".")[0] for m in sys.modules})
print(json.dumps({"failed": failed, "tops": tops, "stdlib": sorted(sys.stdlib_module_names)}))
"""


def _moved() -> list[str]:
    closure = json.loads((TABLES / "closure.json").read_text(encoding="utf-8"))["modules"]
    sides = json.loads((TABLES / "modules.json").read_text(encoding="utf-8"))["modules"]
    pure = [name for name, row in closure.items() if row["class"] == "pure" and sides[name]["side"] == "engine"]
    return sorted([*pure, *MOVED_WITH_ITS_IMPORTER])


def test_the_tables_name_34_pure_engine_modules_and_one_more_moved_with_its_importer() -> None:
    # 31 moved in Phase 1. Two worker scripts are pure too, and each moved with the module that starts it: rf_worker.py
    # with the calibration store, and fabric_worker.py with fabric_refresh.py. coordinator.py, the holder of the config
    # entry's values and of the saved room list, moved in Phase 2 with the topic `status`: the module table had given
    # it to the bridge.
    assert len(_moved()) == 35 and {"rf_worker", "fabric_worker", "coordinator"} <= set(_moved())
    sides = json.loads((TABLES / "modules.json").read_text(encoding="utf-8"))["modules"]
    for name, importer in MOVED_WITH_ITS_IMPORTER.items():
        assert sides[name]["side"] == "engine" and sides[name]["closure"] == "hass_object"
        assert f"from . import {name}" in (PACKAGE / f"{importer}.py").read_text(encoding="utf-8")


def test_each_moved_module_is_in_the_engine_package_and_no_longer_in_the_integrations_folder() -> None:
    for name in _moved():
        assert (PACKAGE / f"{name}.py").is_file(), f"{name}.py is not in the engine package"
        assert not (LEGACY_FOLDER / f"{name}.py").exists(), f"{name}.py is still in the integration's folder"


def test_a_legacy_module_is_in_one_place_only_and_each_engine_module_names_no_hass_object() -> None:
    """Phase 2 moves more modules. Each one leaves the integration's folder when its engine form exists.

    A module with the side `split` can keep a file there for the bridge's part. Then no function, class or value
    is in both files.
    """
    legacy = set(json.loads((TABLES / "closure.json").read_text(encoding="utf-8"))["modules"])
    sides = json.loads((TABLES / "modules.json").read_text(encoding="utf-8"))["modules"]
    # Each package has its own `__init__.py`: the engine's is no form of the integration's.
    in_engine = sorted(p.stem for p in PACKAGE.glob("*.py") if p.stem in legacy and p.stem != "__init__")
    assert len(in_engine) >= 34 and {"object_store", "device_detail"} <= set(in_engine)

    def _defined(path: Path) -> set[str]:
        found: set[str] = set()
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                found.add(node.name)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                found |= {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        return found

    in_both = []
    for name in in_engine:
        if (LEGACY_FOLDER / f"{name}.py").exists():
            # A file of command handlers has the side `command`: the integration's file keeps each command's schema
            # and access rule for the bridge, and the engine's file holds the bodies of the commands of the engine's
            # side (CONVERSION_PLAN.md, section 6).
            assert sides[name]["side"] in ("split", "command"), f"{name}.py is in the engine package and in the integration's folder"
            # Each file has a logger of its own under the usual name. A logger is no rule and no data.
            shared = (_defined(LEGACY_FOLDER / f"{name}.py") & _defined(PACKAGE / f"{name}.py")) - {"_LOGGER"}
            gates = ONE_GATE_ON_EACH_SIDE.get(name, set()) | ONE_FORM_ON_EACH_SIDE_UNTIL_PHASE_3.get(name, set())
            assert gates <= shared, f"{name}.py: {sorted(gates - shared)} is in a table of the names on each side and not in both files"
            shared -= gates
            assert not shared, f"{name}.py holds {sorted(shared)} in the engine package and in the integration's folder"
            in_both.append(name)
        tree = ast.parse((PACKAGE / f"{name}.py").read_text(encoding="utf-8"))
        names = {node.arg for node in ast.walk(tree) if isinstance(node, ast.arg)} | {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        assert "hass" not in names, f"{name}.py names a hass object"
    assert set(ONE_GATE_ON_EACH_SIDE) <= set(in_both), "the table of the gates names a module that is not on each side"
    assert set(ONE_FORM_ON_EACH_SIDE_UNTIL_PHASE_3) <= set(in_both), "the table of the forms names a module that is not on each side"
    assert in_both == ["ai_wizard", "area_rename", "bright_import", "espresense_mqtt", "house3d_library", "house3d_models", "house3d_people", "house_import", "licence", "onboarding", "perf_sampler", "plan_ai_write", "plan_carry", "presence_coordinator",
                       "private_ble_resolver", "scan_correct", "settings_store", "setup_checks", "snapshot_builder", "starter_house", "subzones", "tasmota_ble", "util", "vacuum_run", "ws_adaptive", "ws_bright_import", "ws_calibration", "ws_capture", "ws_common", "ws_companion",
                       "ws_devices", "ws_diagnostics", "ws_fabric", "ws_floorplan_import", "ws_forensics", "ws_guests", "ws_house3d", "ws_house3d_import", "ws_house3d_stairs", "ws_maps", "ws_objects", "ws_occupancy", "ws_radios", "ws_settings", "ws_subzones", "ws_tx_strength", "ws_vacuum"], "the list of the split modules with a file on each side changed: read each new one"


def test_each_import_of_an_engine_module_names_a_file_of_the_engine_package() -> None:
    """Also an import inside a function. Such an import of a module that has not moved fails only when the function
    runs, so the tests of the moved module failed for it after the splitter had moved them.

    The table imports-waiting.json names each import that waits for its module, with the reason. A row goes when
    its module has moved.
    """
    def _exists(parts: list[str]) -> bool:
        path = PACKAGE.joinpath(*parts)
        return path.with_suffix(".py").is_file() or (path / "__init__.py").is_file()

    missing: dict[tuple[str, str], str] = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        base = list(path.relative_to(PACKAGE).parts[:-1])
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ImportFrom) or node.level == 0:
                continue
            up = base[:len(base) - (node.level - 1)] if node.level > 1 else base
            targets = [up + node.module.split(".")] if node.module else [up + [alias.name] for alias in node.names]
            for target in targets:
                if not _exists(target):
                    missing[(path.relative_to(PACKAGE).with_suffix("").as_posix(), ".".join(target))] = f"line {node.lineno}"
    rows = json.loads((TABLES / "imports-waiting.json").read_text(encoding="utf-8"))["waiting"]
    waiting = {(row["module"], row["imports"]) for row in rows}
    assert all(row["why"].strip() for row in rows), "a row gives no reason"
    not_named = sorted(f"{module}.py, {missing[(module, target)]}: {target}" for module, target in set(missing) - waiting)
    assert not_named == [], "an engine module imports a module that the engine package does not hold"
    assert sorted(waiting - set(missing)) == [], "a row of imports-waiting.json names an import that waits no more"


def test_each_name_that_an_engine_module_imports_from_another_is_in_that_modules_file() -> None:
    """A legacy module can have a file on each side. The engine's file then holds a part of the legacy names. An
    import of a name that stayed with the bridge finds the file and not the name, so it fails only when its line
    runs. The case above sees the file alone: it took the row of location_truth_store.py for vacuum_run.py as done
    when the engine's vacuum_run.py held one other constant.
    """
    def _bound(path: Path) -> set[str]:
        table = symtable.symtable(path.read_text(encoding="utf-8"), str(path), "exec")
        return {s.get_name() for s in table.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}

    bound: dict[Path, set[str]] = {}
    not_there: list[str] = []
    for path in sorted(PACKAGE.rglob("*.py")):
        base = list(path.relative_to(PACKAGE).parts[:-1])
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ImportFrom) or node.level == 0 or not node.module:
                continue
            up = base[:len(base) - (node.level - 1)] if node.level > 1 else base
            target = PACKAGE.joinpath(*up, *node.module.split("."))
            source = target.with_suffix(".py") if target.with_suffix(".py").is_file() else target / "__init__.py"
            if not source.is_file():
                continue                    # a module that the package does not hold: the case above names it
            names = bound.setdefault(source, _bound(source))
            for alias in node.names:
                submodule = source.name == "__init__.py" and ((target / f"{alias.name}.py").is_file() or (target / alias.name).is_dir())
                if alias.name != "*" and alias.name not in names and not submodule:
                    not_there.append(f"{path.relative_to(PACKAGE).as_posix()}, line {node.lineno}: {alias.name} of {node.module}")
    assert not_there == [], "an engine module imports a name that the engine's file of that module does not hold"


def test_each_attribute_that_an_engine_module_reads_of_another_engine_module_is_in_that_modules_file() -> None:
    """The case above sees `from .module import name`. A module that is imported whole is read as `alias.name`, and
    such a read of a name that the module lacks fails only when its line runs. The snapshot build called
    `device_tables.async_load_tables` inside a try, the function had left the module, and no test saw it: the name
    tables would never have loaded in the engine's process.
    """
    def _bound(path: Path) -> set[str]:
        table = symtable.symtable(path.read_text(encoding="utf-8"), str(path), "exec")
        return {s.get_name() for s in table.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}

    bound: dict[Path, set[str]] = {}
    not_there: list[str] = []
    for path in sorted(PACKAGE.rglob("*.py")):
        base = list(path.relative_to(PACKAGE).parts[:-1])
        tree = ast.parse(path.read_text(encoding="utf-8"))
        # Each whole module of the package that the file imports, by the name that the file gives it. A name that
        # the file also assigns is left out: such a name can be another object at the read.
        modules: dict[str, Path] = {}
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or node.level == 0:
                continue
            up = base[:len(base) - (node.level - 1)] if node.level > 1 else base
            for alias in node.names:
                source = PACKAGE.joinpath(*up, *(node.module.split(".") if node.module else []), alias.name).with_suffix(".py")
                if source.is_file():
                    modules[alias.asname or alias.name] = source
        assigned = {target.id for node in ast.walk(tree) if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.For, ast.With, ast.NamedExpr))
                    for target in ast.walk(node) if isinstance(target, ast.Name) and isinstance(target.ctx, ast.Store)}
        assigned |= {arg.arg for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
                     for arg in [*node.args.args, *node.args.kwonlyargs, *node.args.posonlyargs]}
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and isinstance(node.ctx, ast.Load)):
                continue
            source = modules.get(node.value.id)
            if source is None or node.value.id in assigned or node.attr.startswith("__"):
                continue
            if node.attr not in bound.setdefault(source, _bound(source)):
                not_there.append(f"{path.relative_to(PACKAGE).as_posix()}, line {node.lineno}: {node.value.id}.{node.attr} of {source.name}")
    assert not_there == [], "an engine module reads a name of another engine module that its file does not hold"


def test_no_moved_module_takes_a_hass_object() -> None:
    for name in _moved():
        tree = ast.parse((PACKAGE / f"{name}.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.arg):
                assert node.arg != "hass", f"{name}.py, line {node.lineno}: a parameter named hass"
            elif isinstance(node, ast.Name):
                assert node.id != "hass", f"{name}.py, line {node.lineno}: the name hass"


def test_a_fresh_interpreter_imports_each_moved_module_with_the_standard_library_alone() -> None:
    run = subprocess.run([sys.executable, "-c", IMPORT_EACH, json.dumps(_moved())], cwd=ENGINE, capture_output=True, text=True,
                         timeout=120, check=False, env={"PYTHONPATH": str(ENGINE), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")})
    assert run.returncode == 0, run.stderr
    result = json.loads(run.stdout)
    assert result["failed"] == {}
    outside = [top for top in result["tops"] if top not in result["stdlib"] and top != "padspan_engine" and not top.startswith("_")]
    assert outside == [], f"an import of a moved module loads {outside}"


def test_the_name_tables_moved_with_their_module_and_answer() -> None:
    assert sorted(p.name for p in (PACKAGE / "data").iterdir()) == ["bt_companies.tsv", "bt_members.tsv", "mac_makers.bin"]
    assert not (LEGACY_FOLDER / "data").exists()
    from padspan_engine import device_tables
    device_tables.load_tables()
    sizes = device_tables.table_sizes()
    assert all(count > 100 for count in sizes.values()), sizes
    assert "Apple" in (device_tables.company(0x004C) or "")


@needs_legacy_worktree
def test_the_inputs_inventory_is_current_with_the_module_table() -> None:
    """A move changes a module's side in modules.json, and ha-inputs.json lists each module by that side. This file
    runs at each move, so the inventory cannot stay behind the module table until the whole check list runs."""
    run = subprocess.run([sys.executable, str(REPO / "tools" / "conversion" / "ha_inputs.py"), "--check", str(TABLES / "ha-inputs.json")],
                         cwd=REPO, capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
