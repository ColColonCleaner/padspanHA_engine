# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The check of the tree's properties that no linter rule holds (tools/conversion/static_checks.py).

Each case builds a small made-up tree in a temporary folder, runs the check on
it and compares the faults. The made-up tree is sound, and a case with a break
changes one text of one file.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools" / "conversion"
sys.path.insert(0, str(TOOLS))

import static_checks  # noqa: E402

LEGACY = "custom_components/padspan_ha/"
ENGINE = LEGACY + "engine/padspan_engine/"
TABLES = "tools/conversion/tables/"
EACH_SIDE = TABLES + "modules-on-each-side.json"
SITES = static_checks.SiteTables(
    in_the_two_setups=frozenset({"setup:den"}),
    kept_whole={"lamp:draw": ["engine/padspan_engine/lamp.py", "lamp.py"]},
    waits_for_the_bridges_feed=frozenset({"attic:open"}),
)

# den is pure, and hall moved with it. lamp is split, and it waits for attic, which has not moved.
FILES = {
    TABLES + "closure.json": """{"modules": {
 "__init__": {"class": "bound"},
 "attic": {"class": "bound"},
 "den": {"class": "pure"},
 "hall": {"class": "hass_object"},
 "lamp": {"class": "bound"}
}}
""",
    TABLES + "modules.json": """{"modules": {
 "__init__": {"side": "bridge", "closure": "bound"},
 "attic": {"side": "engine", "closure": "bound"},
 "den": {"side": "engine", "closure": "pure"},
 "hall": {"side": "engine", "closure": "hass_object"},
 "lamp": {"side": "split", "closure": "bound"}
}}
""",
    TABLES + "imports-waiting.json": """{"waiting": [
 {"module": "lamp", "imports": "attic", "why": "the store of the attic moves later"}
]}
""",
    EACH_SIDE: """{
 "moved": {
  "count": 2,
  "among": ["den"]
 },
 "moved_with_its_importer": {"modules": {"hall": "den"}},
 "in_engine": {
  "least": 3,
  "among": ["lamp"]
 },
 "one_gate_on_each_side": {"modules": {
  "lamp": ["lamp_gate"]
 }},
 "one_form_on_each_side_until_phase_3": {"modules": {
  "lamp": ["Lamp"]
 }},
 "on_each_side": {"modules": [
  "lamp"
 ]}
}
""",
    LEGACY + "__init__.py": '_quiet_error("setup:den")\n',
    LEGACY + "lamp.py": '_LOGGER = 1\n\n\ndef lamp_gate(hass):\n    _quiet_error("lamp:draw")\n\n\nclass Lamp:\n    pass\n\n\nBRIDGE_PART = 2\n',
    LEGACY + "ws_settings.py": '_NUMBER_KEYS = ("den_delay", "attic_key", "hall_delay")\n',
    ENGINE + "__init__.py": "",
    ENGINE + "den.py": 'from . import hall\nfrom .hall import WIDTH\n\nSIZE = hall.WIDTH + WIDTH\n_QUIET_COUNTS["den:read"] += 1\n',
    ENGINE + "hall.py": "WIDTH = 2\n",
    ENGINE + "lamp.py": ('from .storage import importer\n\n_LOGGER = 1\n\n\ndef lamp_gate(engine):\n    from .attic import OPEN\n'
                         '    _quiet_error("lamp:draw")\n    return OPEN, importer\n\n\nclass Lamp:\n    pass\n'),
    ENGINE + "start.py": '_quiet_error("setup:den")\n',
    ENGINE + "quiet_errors.py": ('MAX_SITES = 9\nOVERFLOW = "other:site"\nREPORT_MORE = "more"\nnote = lambda name: _quiet_error(name)\nSITES = frozenset("""\n'
                                 'attic:open\nden:read\nlamp:draw\nsetup:den\n""".split())\n'),
    ENGINE + "ws_settings.py": '_NUMBER_KEYS = ("den_delay", "hall_delay")\n',
    ENGINE + "storage/__init__.py": "",
    ENGINE + "storage/importer.py": 'def belongs_to_the_bridge(key):\n    return key.startswith("attic")\n',
}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for name, text in FILES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return tmp_path


def change(root: Path, name: str, old: str, new: str) -> None:
    path = root / name
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, (name, old)
    path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


def part(root: Path, name: str) -> static_checks.Result:
    return static_checks.run_part(name, static_checks.Tree(root, SITES))


@pytest.mark.parametrize(("name", "examined"), [
    ("moved-table", {"moved modules": 2}),
    ("moved-place", {"moved modules": 2}),
    ("one-place", {"engine modules": 3, "modules on each side": 1}),
    ("import-files", {"imports": 4, "imports that wait": 1}),
    ("import-names", {"imported names": 2}),
    ("module-attributes", {"attribute reads": 1}),
    ("moved-hass", {"moved modules": 2}),
    ("quiet-sites", {"counting lines": 5, "listed sites": 4}),
    ("number-keys", {"legacy keys": 3, "engine keys": 2}),
])
def test_a_sound_tree_passes_each_part_with_the_count_of_what_it_examined(root: Path, name: str, examined: dict) -> None:
    assert part(root, name) == static_checks.Result([], examined)


def test_the_cases_above_cover_each_part() -> None:
    marks = test_a_sound_tree_passes_each_part_with_the_count_of_what_it_examined.pytestmark
    assert [row[0] for row in marks[0].args[1]] == list(static_checks.PARTS)


@pytest.mark.parametrize(("name", "file", "old", "new", "faults"), [
    ("moved-table", EACH_SIDE, '"count": 2', '"count": 3', [f"{EACH_SIDE}, line 3: the tables name 2 moved modules, not 3"]),
    ("moved-table", EACH_SIDE, '"among": ["den"]', '"among": ["den", "lamp"]', [f"{EACH_SIDE}, line 4: lamp is not among the moved modules"]),
    ("moved-table", TABLES + "modules.json", '"closure": "hass_object"', '"closure": "pure"',
     [f"{TABLES}modules.json, line 5: hall moved with its importer, so its side is engine and its closure hass_object"]),
    ("moved-table", ENGINE + "den.py", "from . import hall\n", "import hall\n",
     [f"{ENGINE}den.py, line 1: the file does not import hall, which moved with it"]),
    ("one-place", EACH_SIDE, '"least": 3', '"least": 4', [f"{EACH_SIDE}, line 8: the engine package holds 3 legacy modules, fewer than 4"]),
    ("one-place", EACH_SIDE, '"among": ["lamp"]', '"among": ["lamp", "attic"]', [f"{EACH_SIDE}, line 9: attic is not in the engine package"]),
    ("one-place", TABLES + "modules.json", '"side": "split"', '"side": "engine"',
     [f"{LEGACY}lamp.py, line 1: lamp.py is in the engine package and in the integration's folder, and its side is engine"]),
    ("one-place", ENGINE + "lamp.py", "_LOGGER = 1\n", "_LOGGER = 1\nBRIDGE_PART = 3\n",
     [f"{ENGINE}lamp.py, line 4: BRIDGE_PART is in lamp.py of the engine package and of the integration's folder"]),
    ("one-place", LEGACY + "lamp.py", "class Lamp:", "class Other:",
     [f"{EACH_SIDE}, line 15: Lamp of lamp.py is in the table one_form_on_each_side_until_phase_3 and not in both files"]),
    ("one-place", EACH_SIDE, '  "lamp": ["lamp_gate"]\n', '  "lamp": ["lamp_gate"],\n  "den": ["SIZE"]\n',
     [f"{EACH_SIDE}, line 13: the table one_gate_on_each_side names den, which has no file on each side"]),
    ("one-place", EACH_SIDE, '[\n  "lamp"\n ]', "[]",
     [f"{LEGACY}lamp.py, line 1: lamp has a file on each side and is not in the table on_each_side: read it"]),
    ("one-place", EACH_SIDE, '[\n  "lamp"\n ]', '[\n  "lamp",\n  "den"\n ]',
     [f"{EACH_SIDE}, line 19: den is in the table on_each_side and has no file on each side"]),
    ("one-place", EACH_SIDE, '[\n  "lamp"\n ]', '["lamp", "lamp"]',
     [f"{EACH_SIDE}, line 17: the table on_each_side does not hold each name once in the order of the names"]),
    ("one-place", ENGINE + "lamp.py", "lamp_gate(engine):\n", "lamp_gate(hass):\n    hass\n",
     [f"{ENGINE}lamp.py, line 6: a parameter named hass", f"{ENGINE}lamp.py, line 7: the name hass"]),
    ("import-files", ENGINE + "den.py", "from . import hall\n", "from . import hall, cellar\n",
     [f"{ENGINE}den.py, line 1: the engine package holds no module cellar"]),
    ("import-files", ENGINE + "lamp.py", "from .storage import importer", "from .storage.cellar import importer",
     [f"{ENGINE}lamp.py, line 1: the engine package holds no module storage.cellar"]),
    ("import-files", ENGINE + "lamp.py", "from .attic import OPEN", "OPEN = 1",
     [f"{TABLES}imports-waiting.json, line 2: the import of attic in lamp.py waits no more"]),
    ("import-files", TABLES + "imports-waiting.json", "the store of the attic moves later", " ",
     [f"{TABLES}imports-waiting.json, line 2: the row gives no reason"]),
    ("import-names", ENGINE + "den.py", "import WIDTH", "import DEPTH", [f"{ENGINE}den.py, line 2: the engine's file of hall does not hold DEPTH"]),
    ("module-attributes", ENGINE + "den.py", "hall.WIDTH", "hall.DEPTH",
     [f"{ENGINE}den.py, line 4: hall.py does not hold DEPTH, read as hall.DEPTH"]),
    ("moved-hass", ENGINE + "hall.py", "WIDTH = 2\n", "WIDTH = 2\n\n\ndef load(hass):\n    pass\n",
     [f"{ENGINE}hall.py, line 4: a parameter named hass"]),
    ("quiet-sites", LEGACY + "__init__.py", "setup:den", "den:read",
     [f"{ENGINE}quiet_errors.py, line 9: the site setup:den is in the table in_the_two_setups of tools/conversion/static_checks.py "
      "and not once in each setup",
      f"{LEGACY}__init__.py, line 1: the site den:read is used 2 times, and each handler has its own",
      f"{ENGINE}den.py, line 5: the site den:read is used 2 times, and each handler has its own"]),
    ("quiet-sites", LEGACY + "lamp.py", '    _quiet_error("lamp:draw")\n', "    pass\n",
     [f"{ENGINE}quiet_errors.py, line 8: the site lamp:draw is in the table kept_whole of tools/conversion/static_checks.py "
      "and not once in each of engine/padspan_engine/lamp.py, lamp.py"]),
    ("quiet-sites", ENGINE + "den.py", "den:read", "den:write",
     [f"{ENGINE}den.py, line 5: the site den:write is not in SITES of quiet_errors.py",
      f"{ENGINE}quiet_errors.py, line 7: no handler uses the site den:read: take it out of SITES"]),
    ("quiet-sites", ENGINE + "hall.py", "WIDTH = 2\n", 'WIDTH = 2\n_quiet_error("attic:open")\n',
     [f"{ENGINE}hall.py, line 2: a handler uses the site attic:open again: take it out of the table waits_for_the_bridges_feed "
      "of tools/conversion/static_checks.py"]),
    ("quiet-sites", ENGINE + "hall.py", "WIDTH = 2\n", "WIDTH = 2\n_quiet_error(WIDTH)\n",
     [f"{ENGINE}hall.py, line 2: the site of the counting line is no fixed text"]),
    ("quiet-sites", ENGINE + "quiet_errors.py", "MAX_SITES = 9", "MAX_SITES = 4",
     [f"{ENGINE}quiet_errors.py, line 1: SITES holds 4 names, and MAX_SITES is 4"]),
    ("quiet-sites", ENGINE + "quiet_errors.py", 'OVERFLOW = "other:site"', 'OVERFLOW = "den:read"',
     [f"{ENGINE}quiet_errors.py, line 7: SITES holds the reserved name den:read"]),
    ("number-keys", ENGINE + "ws_settings.py", '"den_delay", "hall_delay"', '"hall_delay",',
     [f"{ENGINE}ws_settings.py, line 1: _NUMBER_KEYS lacks den_delay, an engine key of the legacy tuple"]),
    ("number-keys", ENGINE + "ws_settings.py", '"den_delay", "hall_delay"', '"hall_delay", "den_delay"',
     [f"{ENGINE}ws_settings.py, line 1: _NUMBER_KEYS does not hold each key once in the legacy order"]),
    ("number-keys", ENGINE + "ws_settings.py", '"den_delay", ', '"den_delay", "attic_key", ',
     [f"{ENGINE}ws_settings.py, line 1: _NUMBER_KEYS holds attic_key, which is no engine key of the legacy tuple",
      f"{ENGINE}ws_settings.py, line 1: _NUMBER_KEYS holds 3 keys, not fewer than the 3 of the legacy tuple"]),
])
def test_a_break_gives_the_fault_with_its_file_and_line(root: Path, name: str, file: str, old: str, new: str, faults: list[str]) -> None:
    change(root, file, old, new)
    assert part(root, name).faults == faults


def test_a_moved_module_that_stays_in_the_integrations_folder_or_lacks_in_the_package_is_a_fault(root: Path) -> None:
    (root / ENGINE / "hall.py").rename(root / LEGACY / "hall.py")
    assert part(root, "moved-place").faults == [
        f"{TABLES}modules.json, line 5: hall.py is not in the engine package",
        f"{LEGACY}hall.py, line 1: hall.py is still in the integration's folder"]


def test_a_site_in_the_two_setups_that_the_table_lacks_is_a_fault(root: Path) -> None:
    tree = static_checks.Tree(root, SITES._replace(in_the_two_setups=frozenset()))
    assert static_checks.run_part("quiet-sites", tree).faults == [
        f"{LEGACY}__init__.py, line 1: the site setup:den is in the two setups and not in the table in_the_two_setups of "
        "tools/conversion/static_checks.py: read it"]


def test_a_part_that_examined_nothing_is_a_fault(root: Path) -> None:
    change(root, ENGINE + "den.py", "SIZE = hall.WIDTH + WIDTH", "SIZE = WIDTH")
    assert part(root, "module-attributes") == static_checks.Result(
        [f"{ENGINE.rstrip('/')}, line 1: the part examined no attribute reads"], {"attribute reads": 0})


def test_a_file_that_does_not_parse_or_is_absent_is_a_fault_and_does_not_end_the_run(root: Path) -> None:
    change(root, ENGINE + "hall.py", "WIDTH = 2\n", "WIDTH = 2\ndef x(:\n")
    assert part(root, "moved-hass").faults == [f"{ENGINE}hall.py, line 2: the file does not parse: invalid syntax"]
    (root / ENGINE / "hall.py").unlink()
    assert part(root, "moved-hass").faults == [f"{ENGINE}hall.py, line 1: the file cannot be read: No such file or directory"]


def test_an_engine_module_that_fails_at_its_import_is_a_fault(root: Path) -> None:
    change(root, ENGINE + "storage/importer.py", "def belongs", "import no_such_module\n\n\ndef belongs")
    assert part(root, "number-keys").faults == [
        f"{ENGINE}__init__.py, line 1: an import of the engine package failed: ModuleNotFoundError: No module named 'no_such_module'"]


def test_the_run_prints_each_fault_and_the_counts_and_gives_the_exit_code(root: Path, capsys) -> None:
    assert static_checks.main(["--check", str(root)], site_tables=SITES) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1 and out[0].startswith("PASS: 9 parts, 0 faults. Examined: moved-table: 2 moved modules; ")
    change(root, ENGINE + "den.py", "import WIDTH", "import DEPTH")
    assert static_checks.main(["--check", str(root)], site_tables=SITES) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"FAULT: import-names: {ENGINE}den.py, line 2: the engine's file of hall does not hold DEPTH"
    assert len(out) == 2 and out[1].startswith("FAIL: 9 parts, 1 faults. Examined: ")


def test_the_script_fails_as_a_command_on_a_tree_with_a_break(root: Path) -> None:
    change(root, EACH_SIDE, '"count": 2', '"count": 3')
    run = subprocess.run([sys.executable, str(TOOLS / "static_checks.py"), "--check", str(root)], capture_output=True, text=True, check=False)
    assert run.returncode == 1, run.stderr
    assert f"FAULT: moved-table: {EACH_SIDE}, line 3: the tables name 2 moved modules, not 3" in run.stdout.splitlines()
