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
COMMIT = "../starting-commit/" + LEGACY
SITES = static_checks.SiteTables(
    in_the_two_setups=frozenset({"setup:den"}),
    kept_whole={"lamp:draw": ["engine/padspan_engine/lamp.py", "lamp.py"]},
    waits_for_the_bridges_feed=frozenset({"attic:open"}),
)

# The schema of the settings command, which is the same in the tree and at the starting commit.
SETTINGS_COMMAND = """

@websocket_api.websocket_command({
    "type": "padspan_ha/settings_set", vol.Optional("den_delay"): vol.Coerce(int), vol.Optional("hall_delay"): vol.Coerce(float),
    vol.Optional("attic_key"): vol.Coerce(int),
    vol.Optional("room_change_delay_s"): vol.Coerce(float),
    vol.Optional("kalman_q"): vol.Coerce(float),
    vol.Optional("atlas_3d_home_idle_s"): vol.Any(vol.Coerce(float), None),
    vol.Optional("occupancy_dwell_min"): vol.Any(int, float, str, None),
})
async def ws_settings_set(hass, connection, msg):
    return None
"""
ROOMS_COMMAND = """from .rules import ROOMS_MAX


@websocket_api.websocket_command({"type": "padspan_ha/rooms_put", vol.Required("names"): vol.Length(max=ROOMS_MAX)})
async def ws_rooms_put(hass, connection, msg):
    return None
"""

# den is pure, and hall moved with it. lamp is split, and it waits for attic, which has not moved. ws_rooms holds a
# command handler, and its file is in the integration's folder alone.
FILES = {
    TABLES + "closure.json": """{"modules": {
 "__init__": {"class": "bound", "file": "__init__.py"},
 "attic": {"class": "bound", "file": "attic.py"},
 "den": {"class": "pure", "file": "den.py"},
 "hall": {"class": "hass_object", "file": "hall.py"},
 "lamp": {"class": "bound", "file": "lamp.py"},
 "ws_rooms": {"class": "bound", "file": "ws_rooms.py"}
}}
""",
    TABLES + "modules.json": """{"sides": ["engine", "split", "bridge", "command", "retire"], "modules": {
 "__init__": {"side": "bridge", "closure": "bound", "file": "__init__.py"},
 "attic": {"side": "engine", "closure": "bound", "file": "attic.py", "needs": "its store moves first"},
 "den": {"side": "engine", "closure": "pure", "file": "den.py"},
 "hall": {"side": "engine", "closure": "hass_object", "file": "hall.py", "needs": "it takes the engine"},
 "lamp": {"side": "split", "closure": "bound", "file": "lamp.py", "needs": "its pure part moves alone"},
 "ws_rooms": {"side": "command", "closure": "bound", "file": "ws_rooms.py"}
}}
""",
    TABLES + "stores.json": """{
 "owners": ["engine", "bridge", "split", "none"],
 "forms": ["tables", "json_row", "files", "ha_store", "none"],
 "stores": [
  {"name": "padspan_ha.settings", "kind": "store", "owner": "split", "form": "tables", "basis": "plan", "holds": "the settings"},
  {"name": "padspan_ha.vacuum_auth", "kind": "store", "owner": "bridge", "form": "ha_store", "basis": "rows", "holds": "a sign-in"},
  {"name": "padspan_ha.den_note", "kind": "title", "owner": "none", "form": "none", "basis": "name", "holds": "a title"}
 ]
}
""",
    TABLES + "commands.json": """{"counts": {"read": 9, "act": 2}, "commands": [
 {"type": "padspan_ha/alerts_get", "class": "read", "side": "bridge", "fate": "topic", "admin": "never"},
 {"type": "padspan_ha/calibration_get", "class": "read", "side": "engine", "fate": "topic", "admin": "never"},
 {"type": "padspan_ha/forensics_license_reveal", "class": "read", "side": "bridge", "fate": "command", "admin": "always"},
 {"type": "padspan_ha/house3d_get", "class": "read", "side": "engine", "fate": "topic", "admin": "never"},
 {"type": "padspan_ha/live_snapshot", "class": "read", "side": "engine", "fate": "topic", "admin": "never"},
 {"type": "padspan_ha/lost_and_found_forget", "class": "act", "side": "engine", "admin": "never"},
 {"type": "padspan_ha/maps_list", "class": "read", "side": "engine", "fate": "topic", "admin": "never"},
 {"type": "padspan_ha/movement_get", "class": "read", "side": "engine", "fate": "topic", "admin": "never"},
 {"type": "padspan_ha/settings_get", "class": "read", "side": "engine", "fate": "topic", "admin": "never"},
 {"type": "padspan_ha/status", "class": "read", "side": "engine", "fate": "topic", "admin": "never"},
 {"type": "padspan_ha/subzone_from_piece", "class": "act", "side": "engine", "admin": "never"}
]}
""",
    TABLES + "commands-extra.json": """{"overrides": {
 "padspan_ha/live_snapshot": {"class": "read", "why": "each screen repeats it"}
}}
""",
    TABLES + "commands-added.json": """{"commands": [
 {"type": "padspan_ha/calibration_points", "sender": "client", "side": "engine", "class": "read", "fate": "command", "admin": "never",
  "module": "ws_calibration.py", "fields": {
   "after": {"kind": "integer", "required": false, "default": 0, "holds": "the first point"}},
  "result": {"points": "the page"}, "why": "a client reads the points in pages and no topic holds them"},
 {"type": "padspan_ha/house3d_person_removed", "sender": "bridge", "side": "engine", "class": "act", "fate": "command",
  "module": "house3d_people.py", "fields": {}, "when": "Home Assistant removes the person",
  "result": {"figure": "true"}, "why": "the figure is data of the engine and the event is not"},
 {"type": "padspan_ha/house3d_person_renamed", "sender": "bridge", "side": "engine", "class": "act", "fate": "command",
  "module": "house3d_people.py", "fields": {}, "when": "Home Assistant renames the person",
  "result": {"figure": "true"}, "why": "the figure is data of the engine and the event is not"},
 {"type": "padspan_ha/area_renamed", "sender": "bridge", "side": "engine", "class": "act", "fate": "command",
  "module": "area_rename.py", "fields": {
   "old": {"kind": "text", "required": true, "holds": "the old name"}, "new": {"kind": "text", "required": true, "holds": "the new name"}},
  "when": "Home Assistant renames the area", "result": {"done": "true"}, "why": "the rooms are data of the engine and the event is not"},
 {"type": "padspan_ha/house3d_models_import", "sender": "bridge", "side": "engine", "class": "act", "fate": "command",
  "module": "house3d_models.py", "fields": {
   "file": {"kind": "text", "required": true, "holds": "the path"}, "library": {"kind": "text", "required": false, "default": null, "holds": "the name"},
   "dry_run": {"kind": "boolean", "required": false, "default": true, "holds": "true to count alone"}},
  "when": "a call of the action padspan_ha.models_import", "result": {"pieces": "the count"}, "why": "the models are data of the engine and the action is not"}
]}
""",
    TABLES + "topics.json": """{"faults": [], "topics": {
 "status": {"side": "engine", "holds": "x", "access": "each role", "streams": {"each role": ["entries"]}, "reads": {"padspan_ha/status": {"access": "never", "fields": ["entries"]}}},
 "devices": {"side": "engine", "holds": "x", "access": "each role", "streams": {}, "reads": {"padspan_ha/live_snapshot": {"access": "never", "fields": []}}},
 "people": {"side": "engine", "holds": "x", "access": "each role", "streams": {}, "reads": {}, "from": {"padspan_ha/live_snapshot": {"access": "never"}}},
 "receivers": {"side": "engine", "holds": "x", "access": "each role", "streams": {}, "reads": {}, "from": {"padspan_ha/live_snapshot": {"access": "never"}}},
 "maps": {"side": "engine", "holds": "x", "access": "each role", "streams": {}, "reads": {"padspan_ha/maps_list": {"access": "never", "fields": []}}},
 "map": {"side": "engine", "holds": "x", "parameter": "id", "access": "each role", "streams": {}, "reads": {}, "from": {"padspan_ha/maps_list": {"access": "never"}}},
 "calibration": {"side": "engine", "holds": "x", "access": "each role", "streams": {"each role": ["model"]}, "reads": {"padspan_ha/calibration_get": {"access": "never", "fields": ["model"]}},
  "by a command": {"padspan_ha/calibration_get": {"fields": ["points"]}}},
 "house3d": {"side": "engine", "holds": "x", "access": "each role", "streams": {"each role": ["counts", "data", "enabled", "models", "scan_pieces", "writable"]},
  "reads": {"padspan_ha/house3d_get": {"access": "never", "fields": []}}, "by the bridge": {"padspan_ha/house3d_get": {"fields": ["robot_map", "robot_pieces"]}}},
 "settings": {"side": "engine", "holds": "x", "access": "a stream for each role", "streams": {"administrator": ["attic", "den"], "member": ["den"]},
  "reads": {"padspan_ha/settings_get": {"access": "never", "fields": ["attic", "den"], "field_access": {"attic": "always"}}}},
 "movement": {"side": "engine", "holds": "x", "parameter": "device", "access": "each role", "streams": {}, "reads": {"padspan_ha/movement_get": {"access": "never", "fields": []}}},
 "alerts": {"side": "bridge", "holds": "x", "access": "each role", "streams": {}, "reads": {"padspan_ha/alerts_get": {"access": "never", "fields": []}}}
}}
""",
    TABLES + "settings.json": """{"counts": {"engine": 2, "bridge": 5}, "settings": [
 {"key": "attic_key", "owner": "bridge"},
 {"key": "den_delay", "owner": "engine"},
 {"key": "forensics_license_expires", "owner": "bridge"},
 {"key": "forensics_license_key", "owner": "bridge"},
 {"key": "hall_delay", "owner": "engine"},
 {"key": "license_refused_keys", "owner": "bridge"},
 {"key": "report_locked_key", "owner": "bridge"}
]}
""",
    TABLES + "settings-extra.json": """{"extra": [
 {"key": "license_refused_keys", "owner": "bridge"}
]}
""",
    "tools/conversion/checks.json": """{
 "phase": 1,
 "legacy_worktree": true,
 "checks": [
  {"name": "unit", "args": ["-m", "pytest"], "paths": ["tests/test_conversion_den.py", "tests/test_parity_hall.py"]},
  {"name": "static", "args": ["static_checks.py"], "paths": ["."]}
 ]
}
""",
    "tests/test_conversion_den.py": "",
    "tests/test_parity_hall.py": "",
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
    LEGACY + "ws_settings.py": '_NUMBER_KEYS = ("den_delay", "attic_key", "hall_delay")\n' + SETTINGS_COMMAND,
    LEGACY + "ws_rooms.py": ROOMS_COMMAND,
    LEGACY + "settings_store.py": 'BRIDGE_DEFAULT_SETTINGS: dict = {\n    "attic_key": 7,\n}\n',
    LEGACY + "engine/run_padspan_engine.py": "",
    ENGINE + "data/bt_companies.tsv": "",
    ENGINE + "data/bt_members.tsv": "",
    ENGINE + "data/mac_makers.bin": "",
    ENGINE + "commands.py": """COMMANDS = dict.fromkeys((
    "padspan_ha/area_renamed", "padspan_ha/calibration_points", "padspan_ha/house3d_models_import",
    "padspan_ha/house3d_person_removed", "padspan_ha/house3d_person_renamed", "padspan_ha/lost_and_found_forget"))
READS = frozenset(("padspan_ha/calibration_points",))
""",
    ENGINE + "topics.py": """TOPICS = dict.fromkeys((
    "calibration", "devices", "house3d", "map", "maps", "movement", "people", "receivers", "settings", "status"))
ADMINISTRATOR_ONLY = ()
BY_ROLE = ("settings",)
NOT_YET = ()
PREPARE = {"devices": None}
SHARED_STATE = {"people": "devices", "receivers": "devices"}
""",
    ENGINE + "settings_store.py": 'DEFAULT_SETTINGS: dict = {\n    "den_delay": 5,\n    "hall_delay": 6,\n}\n',
    ENGINE + "storage/tables_generated.py": 'BRIDGE_SETTINGS = frozenset({"attic_key"})\n',
    ENGINE + "rules.py": "ROOMS_MAX = 12\n",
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
    # The worktree of the starting commit stands beside the tree.
    COMMIT + "const.py": "",
    COMMIT + "rules.py": "ROOMS_MAX = 12\n",
    COMMIT + "ws_rooms.py": ROOMS_COMMAND,
    COMMIT + "ws_settings.py": SETTINGS_COMMAND,
    COMMIT + "settings_store.py": 'DEFAULT_SETTINGS: dict = {\n    "den_delay": 5,\n    "attic_key": 7,\n    "hall_delay": 6,\n}\n',
    COMMIT + "stores.py": 'SETTINGS = Store("padspan_ha.settings")\nSIGN_IN = Store("padspan_ha.vacuum_auth")\nTITLE = "padspan_ha.den_note"\n',
}


@pytest.fixture
def root(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.delenv(static_checks.legacy_build.VARIABLE, raising=False)
    root = tmp_path / "tree"
    root.mkdir()
    for name, text in FILES.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return root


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
    ("engine-folder", {"names": 5}),
    ("module-table", {"modules": 6}),
    ("store-table", {"stores": 3, "names of the starting commit": 3}),
    ("command-tables", {"served commands": 6, "legacy commands": 11, "added commands": 5}),
    ("topic-table", {"topics": 11, "served topics": 10}),
    ("settings-table", {"keys": 7, "licence keys": 3}),
    ("settings-defaults", {"engine defaults": 2, "bridge defaults": 1, "defaults of the starting commit": 3}),
    ("command-schemas", {"commands": 2}),
    ("checks-list", {"test files": 2, "checks": 2}),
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
    ("number-keys", LEGACY + "ws_settings.py", '"hall_delay"): vol.Coerce(float)', '"hall_delay"): str',
     [f"{ENGINE}ws_settings.py, line 1: _NUMBER_KEYS holds hall_delay, which the schema of ws_settings_set reads as no number"]),
    ("number-keys", LEGACY + "ws_settings.py", '"kalman_q"): vol.Coerce(float)', '"kalman_q"): vol.Coerce(int)',
     [f'{LEGACY}ws_settings.py, line 8: the schema of ws_settings_set does not hand the text "nan" of kalman_q over: vol.Coerce(int)']),
    ("number-keys", ENGINE + "storage/importer.py", 'startswith("attic")', 'startswith(("attic", "kalman"))',
     [f"{LEGACY}ws_settings.py, line 8: kalman_q belongs to the bridge, and it is a number key of the engine"]),
    ("number-keys", LEGACY + "ws_settings.py", "async def ws_settings_set", "async def ws_other",
     [f"{LEGACY}ws_settings.py, line 1: the file holds no schema of ws_settings_set"]),
    ("module-table", TABLES + "closure.json", '"file": "lamp.py"},\n', '"file": "lamp.py"},\n "cellar": {"class": "pure", "file": "cellar.py"},\n',
     [f"{TABLES}closure.json, line 7: modules.json has no row for cellar"]),
    ("module-table", TABLES + "modules.json", '"ws_rooms": {', '"cellar": {"side": "engine", "closure": "pure", "file": "cellar.py"},\n "ws_rooms": {',
     [f"{TABLES}modules.json, line 7: closure.json does not hold cellar"]),
    ("module-table", TABLES + "modules.json", '"side": "bridge"', '"side": "nobody"',
     [f"{TABLES}modules.json, line 2: the side of __init__ is nobody, which is not in the table's list of sides"]),
    ("module-table", TABLES + "closure.json", '"class": "pure"', '"class": "bound"',
     [f"{TABLES}modules.json, line 4: the class or the file of den is not the one of closure.json"]),
    ("module-table", TABLES + "modules.json", '"file": "den.py"', '"file": "cellar.py"',
     [f"{TABLES}modules.json, line 4: the class or the file of den is not the one of closure.json"]),
    ("module-table", TABLES + "modules.json", "it takes the engine", " ",
     [f"{TABLES}modules.json, line 5: hall goes to the engine and is not pure, and the row does not say what it needs"]),
    ("module-table", TABLES + "modules.json", '"file": "den.py"', '"file": "den.py", "needs": "nothing"',
     [f"{TABLES}modules.json, line 4: den needs no change before a move, and the row says what it needs"]),
    ("module-table", TABLES + "modules.json", '"side": "command"', '"side": "bridge"',
     [f"{TABLES}modules.json, line 1: no module has the side command"]),
    ("store-table", TABLES + "stores.json", "padspan_ha.den_note", "padspan_ha.den_notes",
     [f"starting-commit/{LEGACY}stores.py, line 3: stores.json has no row for padspan_ha.den_note",
      f"{TABLES}stores.json, line 7: no source file of the starting commit names padspan_ha.den_notes"]),
    ("store-table", TABLES + "stores.json", '"holds": "a title"}', '"holds": "a title"},\n  {"name": "padspan_ha.den_note", "kind": "title", '
     '"owner": "none", "form": "none", "basis": "name", "holds": "a title"}', [f"{TABLES}stores.json, line 8: padspan_ha.den_note has 2 rows"]),
    ("store-table", TABLES + "stores.json", '"owner": "none"', '"owner": "nobody"',
     [f"{TABLES}stores.json, line 7: the owner or the form of padspan_ha.den_note is not in the table's own lists"]),
    ("store-table", TABLES + "stores.json", '"form": "ha_store"', '"form": "tables"',
     [f"{TABLES}stores.json, line 6: the form of padspan_ha.vacuum_auth is tables, which does not fit the owner bridge"]),
    ("store-table", TABLES + "stores.json", '"basis": "name"', '"basis": "guess"',
     [f"{TABLES}stores.json, line 7: the basis or the kind of padspan_ha.den_note is not one that tools/conversion/static_checks.py knows"]),
    ("store-table", TABLES + "stores.json", '"kind": "title"', '"kind": "box"',
     [f"{TABLES}stores.json, line 7: the basis or the kind of padspan_ha.den_note is not one that tools/conversion/static_checks.py knows"]),
    ("store-table", TABLES + "stores.json", '"holds": "a title"', '"holds": " "',
     [f"{TABLES}stores.json, line 7: the row of padspan_ha.den_note does not say what it holds"]),
    ("store-table", COMMIT + "stores.py", 'Store("padspan_ha.vacuum_auth")', '"padspan_ha.vacuum_auth"',
     [f"{TABLES}stores.json, line 6: the kind of padspan_ha.vacuum_auth is store, and a Store call of the starting commit does not hold its name"]),
    ("store-table", COMMIT + "stores.py", '"padspan_ha.den_note"', 'Store("padspan_ha.den_note")',
     [f"{TABLES}stores.json, line 7: the kind of padspan_ha.den_note is title, and a Store call of the starting commit holds its name"]),
    ("store-table", TABLES + "stores.json", '"owner": "split"', '"owner": "engine"',
     [f"{TABLES}stores.json, line 5: the owner of padspan_ha.settings is engine, and padspan_ha.settings is the one store that is split"]),
    ("store-table", TABLES + "stores.json", '"owner": "bridge", "form": "ha_store"', '"owner": "split", "form": "tables"',
     [f"{TABLES}stores.json, line 6: the owner of padspan_ha.vacuum_auth is split, and padspan_ha.settings is the one store that is split",
      f"{TABLES}stores.json, line 6: padspan_ha.vacuum_auth holds sign-in data, so its owner is the bridge"]),
    ("command-tables", TABLES + "commands.json", '"padspan_ha/status"', '"padspan_ha/settings_get"',
     [f"{TABLES}commands.json, line 11: padspan_ha/settings_get has 2 rows"]),
    ("command-tables", TABLES + "commands.json", '"read": 9', '"read": 8', [f"{TABLES}commands.json, line 1: the counts do not sum to the 11 commands"]),
    ("command-tables", TABLES + "commands.json", '"side": "bridge", "fate": "topic"', '"side": "nobody", "fate": "topic"',
     [f"{TABLES}commands.json, line 2: padspan_ha/alerts_get has no class or no side"]),
    ("command-tables", TABLES + "commands.json", '"side": "bridge", "fate": "topic"', '"side": "bridge"',
     [f"{TABLES}commands.json, line 2: a read has a fate and an act has none, and padspan_ha/alerts_get breaks that"]),
    ("command-tables", TABLES + "commands.json", '_piece", "class": "act"', '_piece", "class": "read", "fate": "command"',
     [f"{TABLES}commands.json, line 12: padspan_ha/subzone_from_piece is an act"]),
    ("command-tables", TABLES + "commands.json", '"fate": "command", "admin": "always"', '"fate": "topic", "admin": "always"',
     [f"{TABLES}commands.json, line 4: padspan_ha/forensics_license_reveal gives the licence key, so it stays a command of the bridge"]),
    ("command-tables", TABLES + "commands-extra.json", "each screen repeats it", " ",
     [f"{TABLES}commands-extra.json, line 2: the override of padspan_ha/live_snapshot gives its reason, and a class, a side or a fate"]),
    ("command-tables", TABLES + "commands-extra.json", '"class": "read"', '"kind": "read"',
     [f"{TABLES}commands-extra.json, line 2: the override of padspan_ha/live_snapshot gives its reason, and a class, a side or a fate"]),
    ("command-tables", TABLES + "commands-added.json", '"sender": "client"', '"sender": "bridge"',
     [f"{TABLES}commands-added.json, line 2: padspan_ha/calibration_points with the sender bridge is not in ADDED_COMMANDS of "
      "tools/conversion/static_checks.py: read it",
      f"{TABLES}commands-added.json, line 2: padspan_ha/calibration_points: the bridge sends it, so it is an act, and the row says when in "
      "five words or more and holds no access rule"]),
    ("command-tables", TABLES + "commands-added.json", '"padspan_ha/house3d_person_removed"', '"padspan_ha/house3d_person_renamed"',
     [f"{TABLES}commands-added.json, line 1: padspan_ha/house3d_person_removed is in ADDED_COMMANDS of tools/conversion/static_checks.py and has no row",
      f"{TABLES}commands-added.json, line 1: a command has two rows",
      f"{ENGINE}commands.py, line 1: the engine serves padspan_ha/house3d_person_removed, which is in neither command table"]),
    ("command-tables", TABLES + "commands-added.json", '"fate": "command", "admin"', '"fate": "none", "admin"',
     [f"{TABLES}commands-added.json, line 2: padspan_ha/calibration_points: its side is engine, its fate is command, and its class is read or act"]),
    ("command-tables", TABLES + "commands-added.json", '"admin": "never"', '"admin": "sometimes"',
     [f"{TABLES}commands-added.json, line 2: padspan_ha/calibration_points: a client sends it, so the row holds an access rule and no `when`"]),
    ("command-tables", TABLES + "commands-added.json", "Home Assistant removes the person", "a removal",
     [f"{TABLES}commands-added.json, line 6: padspan_ha/house3d_person_removed: the bridge sends it, so it is an act, and the row says when in "
      "five words or more and holds no access rule"]),
    ("command-tables", TABLES + "commands-added.json", "a client reads the points in pages and no topic holds them", "pages",
     [f"{TABLES}commands-added.json, line 2: padspan_ha/calibration_points: the row holds a reason of ten words or more, a result and a module file"]),
    ("command-tables", TABLES + "commands-added.json", '"kind": "integer"', '"kind": "whole"',
     [f"{TABLES}commands-added.json, line 2: padspan_ha/calibration_points: the field after has a known kind, says whether it is required, and "
      "says what it holds"]),
    ("command-tables", TABLES + "commands-added.json", '"default": 0, ', "",
     [f"{TABLES}commands-added.json, line 2: padspan_ha/calibration_points: the field after is not required and has no default"]),
    ("command-tables", TABLES + "commands-added.json", '"old": {', '"older": {',
     [f"{TABLES}commands-added.json, line 12: padspan_ha/area_renamed: its fields are old and new"]),
    ("command-tables", TABLES + "commands-added.json", '"default": true', '"default": false',
     [f"{TABLES}commands-added.json, line 16: padspan_ha/house3d_models_import: its fields are file, library and dry_run, file is required, and "
      "dry_run is true by default"]),
    ("command-tables", TABLES + "commands-added.json", "the action padspan_ha.models_import", "another action",
     [f"{TABLES}commands-added.json, line 16: padspan_ha/house3d_models_import: its module is house3d_models.py, and the action "
      "padspan_ha.models_import makes the bridge send it"]),
    ("command-tables", TABLES + "commands.json", '"padspan_ha/status"', '"padspan_ha/area_renamed"',
     [f"{TABLES}commands-added.json, line 12: padspan_ha/area_renamed is a command of the legacy build, so the conversion does not add it",
      f"{ENGINE}commands.py, line 1: the engine serves padspan_ha/area_renamed, which the table gives to the bridge or to a topic",
      f"{ENGINE}commands.py, line 4: the class of padspan_ha/area_renamed is read, and READS lacks it"]),
    ("command-tables", ENGINE + "commands.py", '"padspan_ha/area_renamed", ', "",
     [f"{TABLES}commands-added.json, line 12: the engine does not serve padspan_ha/area_renamed"]),
    ("command-tables", ENGINE + "commands.py", '("padspan_ha/calibration_points",)', '("padspan_ha/calibration_points", "padspan_ha/area_renamed", "cellar")',
     [f"{ENGINE}commands.py, line 4: the class of padspan_ha/area_renamed is act, and READS holds it",
      f"{ENGINE}commands.py, line 4: READS holds cellar, which the engine does not serve"]),
    ("topic-table", TABLES + "topics.json", '"faults": []', '"faults": ["x"]', [f"{TABLES}topics.json, line 1: the table holds 1 faults of its design"]),
    ("topic-table", TABLES + "topics.json", "padspan_ha/alerts_get", "padspan_ha/forensics_license_reveal",
     [f"{TABLES}commands.json, line 2: padspan_ha/alerts_get has the fate topic, and 0 topics hold it",
      f"{TABLES}topics.json, line 15: the topic alerts replaces padspan_ha/forensics_license_reveal, which has no fate topic in commands.json"]),
    ("topic-table", TABLES + "topics.json", '"devices": {"side": "engine", "holds": "x"', '"devices": {"side": "engine", "holds": ""',
     [f"{TABLES}topics.json, line 3: the topic devices has one side and says what it holds"]),
    ("topic-table", TABLES + "topics.json", '"movement": {"side": "engine"', '"movement": {"side": "nobody"',
     [f"{TABLES}topics.json, line 14: the topic movement has one side and says what it holds",
      f"{ENGINE}topics.py, line 1: the engine serves movement, which is no topic of its side in topics.json"]),
    ("topic-table", TABLES + "topics.json", '"reads": {}, "from": {"padspan_ha/maps_list"', '"reads": {"padspan_ha/status": {"access": "never", "fields": []}}, '
     '"from": {"padspan_ha/maps_list"', [f"{TABLES}commands.json, line 11: padspan_ha/status has the fate topic, and 2 topics hold it",
      f"{TABLES}topics.json, line 7: the state of map comes from padspan_ha/maps_list, so it replaces no read and has that read's access rule"]),
    ("topic-table", TABLES + "topics.json", '"member": ["den"]', '"member": ["attic", "den"]',
     [f"{TABLES}topics.json, line 12: the member's stream of settings differs from the fields that a member may read in: attic"]),
    ("topic-table", TABLES + "topics.json", '"from": {"padspan_ha/maps_list": {"access": "never"', '"from": {"padspan_ha/maps_list": {"access": "always"',
     [f"{TABLES}topics.json, line 7: the state of map comes from padspan_ha/maps_list, so it replaces no read and has that read's access rule",
      f"{TABLES}topics.json, line 7: the state of map comes from padspan_ha/maps_list, which any user may call"]),
    ("topic-table", TABLES + "topics.json", '"devices": {', '"cellar": {',
     [f"{TABLES}topics.json, line 1: the plan names the topic devices, and the table lacks it",
      f"{TABLES}topics.json, line 3: the engine does not serve cellar, a topic of its side",
      f"{ENGINE}topics.py, line 1: the engine serves devices, which is no topic of its side in topics.json"]),
    ("topic-table", TABLES + "topics.json", '"parameter": "device"', '"parameter": "id"',
     [f'{TABLES}topics.json, line 14: the parameter of the topic movement is not "device"']),
    ("topic-table", TABLES + "topics.json", '{"fields": ["points"]}', '{"fields": ["model"]}',
     [f"{TABLES}topics.json, line 8: the topic calibration does not give points of padspan_ha/calibration_get apart, by a command"]),
    ("topic-table", TABLES + "topics.json", '"streams": {"each role": ["model"]}', '"streams": {"each role": ["model", "points"]}',
     [f"{TABLES}topics.json, line 8: a stream of calibration holds points, which goes by a command"]),
    ("topic-table", ENGINE + "topics.py", "NOT_YET = ()", 'NOT_YET = ("maps",)',
     [f"{ENGINE}topics.py, line 5: NOT_YET names maps, and the engine serves each topic of its side now"]),
    ("topic-table", ENGINE + "topics.py", 'BY_ROLE = ("settings",)', "BY_ROLE = ()",
     [f"{ENGINE}topics.py, line 4: ADMINISTRATOR_ONLY and BY_ROLE give settings another access rule than topics.json"]),
    ("topic-table", ENGINE + "topics.py", "ADMINISTRATOR_ONLY = ()", 'ADMINISTRATOR_ONLY = ("maps",)',
     [f"{ENGINE}topics.py, line 4: ADMINISTRATOR_ONLY and BY_ROLE give maps another access rule than topics.json"]),
    ("topic-table", ENGINE + "topics.py", '"people": "devices", ', "", [f"{ENGINE}topics.py, line 7: SHARED_STATE does not give people the state of devices"]),
    ("topic-table", ENGINE + "topics.py", '{"devices": None}', '{"devices": None, "map": None}',
     [f"{ENGINE}topics.py, line 7: map reads its store itself, so it is not in PREPARE and not in SHARED_STATE"]),
    ("settings-table", TABLES + "settings.json", '"attic_key"', '"den_delay"', [f"{TABLES}settings.json, line 3: den_delay has 2 rows"]),
    ("settings-table", TABLES + "settings.json", '"engine": 2', '"engine": 3', [f"{TABLES}settings.json, line 1: the counts do not sum to the 7 keys"]),
    ("settings-table", TABLES + "settings-extra.json", "license_refused_keys", "cellar_stamp",
     [f"{TABLES}settings-extra.json, line 2: settings.json has no row for the extra key cellar_stamp"]),
    ("settings-table", TABLES + "settings.json", '"attic_key", "owner": "bridge"', '"attic_licence_note", "owner": "engine"',
     [f"{TABLES}settings.json, line 2: attic_licence_note belongs to the licence, so its owner is the bridge"]),
    ("settings-table", TABLES + "settings.json", '"report_locked_key", "owner": "bridge"', '"report_locked_key", "owner": "engine"',
     [f"{TABLES}settings.json, line 8: report_locked_key belongs to the licence, so its owner is the bridge"]),
    ("settings-defaults", TABLES + "settings.json", '"den_delay", "owner": "engine"', '"den_delay", "owner": "bridge"',
     [f"{ENGINE}settings_store.py, line 2: the default of den_delay is in the engine's file, and its owner in settings.json is bridge"]),
    ("settings-defaults", TABLES + "settings.json", '"attic_key", "owner": "bridge"', '"attic_key", "owner": "engine"',
     [f"{LEGACY}settings_store.py, line 2: the default of attic_key is in the bridge's file, and its owner in settings.json is engine"]),
    ("settings-defaults", ENGINE + "settings_store.py", '"hall_delay": 6,\n', '"hall_delay": 6,\n    "attic_key": 7,\n',
     [f"{ENGINE}settings_store.py, line 4: the default of attic_key is in the engine's file, and its owner in settings.json is bridge",
      f"{ENGINE}settings_store.py, line 4: attic_key has a default on each side",
      f"{ENGINE}settings_store.py, line 4: attic_key is in BRIDGE_SETTINGS of storage/tables_generated.py"]),
    ("settings-defaults", ENGINE + "settings_store.py", '    "hall_delay": 6,\n', "",
     [f"starting-commit/{LEGACY}settings_store.py, line 4: neither side holds the default of hall_delay"]),
    ("settings-defaults", COMMIT + "settings_store.py", '    "hall_delay": 6,\n', "",
     [f"{ENGINE}settings_store.py, line 3: the starting commit has no default of hall_delay"]),
    ("settings-defaults", ENGINE + "settings_store.py", '"hall_delay": 6', '"hall_delay": 8',
     [f"{ENGINE}settings_store.py, line 3: the default of hall_delay is 8, and the starting commit has 6"]),
    ("settings-defaults", LEGACY + "settings_store.py", "BRIDGE_DEFAULT_SETTINGS", "OTHER_SETTINGS",
     [f"{LEGACY}settings_store.py, line 1: the file holds no BRIDGE_DEFAULT_SETTINGS"]),
    ("command-schemas", ENGINE + "rules.py", "12", "13",
     [f"{LEGACY}ws_rooms.py, line 4: the schema of padspan_ha/rooms_put is not the one of the starting commit. Then: ROOMS_MAX = 12. "
      "Now: ROOMS_MAX = 13"]),
    ("command-schemas", LEGACY + "ws_rooms.py", 'vol.Required("names")', 'vol.Optional("names")',
     [f"{LEGACY}ws_rooms.py, line 4: the schema of padspan_ha/rooms_put is not the one of the starting commit. "
      "Then: vol.Required('names'): vol.Length(max=ROOMS_MAX). Now: vol.Optional('names'): vol.Length(max=ROOMS_MAX)"]),
    ("command-schemas", LEGACY + "ws_rooms.py", "padspan_ha/rooms_put", "padspan_ha/rooms_take",
     [f"starting-commit/{LEGACY}ws_rooms.py, line 4: no file of the integration's folder holds the command padspan_ha/rooms_put",
      f"{LEGACY}ws_rooms.py, line 4: the starting commit has no command padspan_ha/rooms_take"]),
    ("command-schemas", LEGACY + "ws_rooms.py", "padspan_ha/rooms_put", "padspan_ha/settings_set",
     [f"{LEGACY}ws_settings.py, line 4: padspan_ha/settings_set has two handlers"]),
    ("checks-list", "tools/conversion/checks.json", '"phase": 1', '"phase": "one"',
     ["tools/conversion/checks.json, line 1: the list names the phase in work as a number and at least one check"]),
    ("checks-list", "tools/conversion/checks.json", '["static_checks.py"]', "[]",
     ["tools/conversion/checks.json, line 6: check 2 of the list has a name, arguments and paths"]),
    ("checks-list", "tools/conversion/checks.json", '"legacy_worktree": true', '"legacy_worktree": false',
     ["tools/conversion/checks.json, line 3: a check of the phase reads the starting commit, so legacy_worktree is true"]),
    ("checks-list", "tools/conversion/checks.json", ', "tests/test_parity_hall.py"', "",
     ["tests/test_parity_hall.py, line 1: checks.json does not name the test file"]),
])
def test_a_break_gives_the_fault_with_its_file_and_line(root: Path, name: str, file: str, old: str, new: str, faults: list[str]) -> None:
    change(root, file, old, new)
    assert part(root, name).faults == faults


@pytest.mark.parametrize("name", ["store-table", "settings-defaults", "command-schemas"])
def test_a_part_that_reads_the_starting_commit_names_an_absent_worktree(root: Path, name: str) -> None:
    (root / COMMIT / "const.py").unlink()               # the file that marks the worktree for legacy.py
    assert part(root, name) == static_checks.Result(
        ["tools/conversion/legacy.py, line 1: no worktree of the starting commit. From the repository's root, run: "
         "git worktree add --detach ../starting-commit 9c6fc55a6"], {})


def test_a_name_that_the_engines_folders_lack_or_hold_beside_theirs_is_a_fault(root: Path) -> None:
    (root / LEGACY / "engine" / "run_padspan_engine.py").rename(root / LEGACY / "engine" / "run_engine.py")
    (root / ENGINE / "data" / "mac_makers.bin").unlink()
    (root / LEGACY / "data").mkdir()
    assert part(root, "engine-folder").faults == [
        f"{LEGACY}engine, line 1: the folder does not hold run_padspan_engine.py",
        f"{LEGACY}engine/run_engine.py, line 1: the folder holds padspan_engine and run_padspan_engine.py and nothing else",
        f"{ENGINE}data, line 1: the folder does not hold mac_makers.bin",
        f"{LEGACY}data, line 1: the name tables moved into the engine package with their module"]


def test_a_file_of_command_handlers_with_a_side_of_its_own_is_a_fault(root: Path) -> None:
    change(root, TABLES + "modules.json", '"retire"]', '"retire", "worker"]')
    change(root, TABLES + "modules.json", '"side": "command"', '"side": "worker"')
    assert part(root, "module-table").faults == [
        f"{TABLES}modules.json, line 7: ws_rooms is a file of command handlers, and its side is worker",
        f"{TABLES}modules.json, line 1: no module has the side command"]


def test_a_schemas_text_holds_each_name_that_it_reads(root: Path) -> None:
    """A schema with a constant of its file, a constant that its file imports from a file of the engine package under
    another name, a constant of a module that moved whole into that package, a function, and a name from outside."""
    (root / ENGINE / "rules.py").write_text("ROOMS_MAX = 12\nSHAPES = ('box', 'ring')\n", encoding="utf-8")
    (root / LEGACY / "ws_rooms.py").write_text(
        "import voluptuous as vol\n"
        "from homeassistant.components import websocket_api\n"
        "from .engine.padspan_engine.rules import SHAPES as KINDS\n"
        "from .rules import ROOMS_MAX\n"
        "_NAMES = vol.All([str], vol.Length(max=ROOMS_MAX))\n"
        "def _finite(value):\n"
        "    return float(value)\n"
        "@websocket_api.websocket_command({'type': 'padspan_ha/rooms_put', vol.Required('names'): _NAMES,\n"
        "                                  vol.Optional('kind'): vol.In(KINDS), vol.Optional('size'): _finite})\n"
        "async def ws_rooms_put(hass, connection, msg):\n"
        "    return None\n", encoding="utf-8")
    tree = static_checks.Tree(root, SITES)
    text, place = static_checks.schemas(tree, tree.legacy)["padspan_ha/rooms_put"]
    assert place == f"{LEGACY}ws_rooms.py, line 8"
    assert text.split("\n") == [
        "'type': 'padspan_ha/rooms_put'",
        "vol.Required('names'): _NAMES",
        "vol.Optional('kind'): vol.In(KINDS)",
        "vol.Optional('size'): _finite",
        "KINDS = ('box', 'ring')",
        "_NAMES = vol.All([str], vol.Length(max=ROOMS_MAX))",
        "ROOMS_MAX = 12",
        "def _finite(value):",
        "    return float(value)",
    ]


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
    assert len(out) == 1 and out[0].startswith("PASS: 18 parts, 0 faults. Examined: moved-table: 2 moved modules; ")
    change(root, ENGINE + "den.py", "import WIDTH", "import DEPTH")
    assert static_checks.main(["--check", str(root)], site_tables=SITES) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"FAULT: import-names: {ENGINE}den.py, line 2: the engine's file of hall does not hold DEPTH"
    assert len(out) == 2 and out[1].startswith("FAIL: 18 parts, 1 faults. Examined: ")


def test_the_script_fails_as_a_command_on_a_tree_with_a_break(root: Path) -> None:
    change(root, EACH_SIDE, '"count": 2', '"count": 3')
    run = subprocess.run([sys.executable, str(TOOLS / "static_checks.py"), "--check", str(root)], capture_output=True, text=True, check=False)
    assert run.returncode == 1, run.stderr
    assert f"FAULT: moved-table: {EACH_SIDE}, line 3: the tables name 2 moved modules, not 3" in run.stdout.splitlines()
