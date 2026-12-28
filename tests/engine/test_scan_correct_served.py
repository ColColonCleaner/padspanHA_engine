# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine serves the four commands of the correction of a plan from a room scan (scan_correct.py), each one
refuses a required field that it does not get, the legacy file forwards each of them, and a robot's link reaches the
engine as the input `robots`. Each case here is new.

The bridge checks each command's schema before it forwards the command, so these cases hold what the engine adds. A
field that the legacy schema marks `vol.Required` (scan_id of scan_correct_preview, scan_id and map_id of
scan_correct_apply, map_id of scan_correct_undo and of scan_correct_hide_note) is read with `field_of`, and its absence
or a wrong kind answers `invalid_format`.

The rules of the engine that read a robot's link (`_robovac_maps` and `map_ident`) read the input `robots` through
robot_links.py. Two constants moved into the engine with the module, and each legacy file that reads one imports it
from the engine's file.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from padspan_engine import commands, inputs, robot_links
from padspan_engine import scan_correct as S
from padspan_engine.command_registry import INVALID
from padspan_engine.contract import messages

from tests.engine.scan_correct_commands import (APPLY, HIDE, PREVIEW, SERVED, UNDO, apply, backups, house, opened, preview,  # noqa: F401
                                                robots, undo)

P = "padspan_ha/"
_ROOT = Path(__file__).resolve().parents[2]
_LEGACY = _ROOT / "custom_components" / "padspan_ha"
_ENGINE = _LEGACY / "engine" / "padspan_engine"
# Each command with a field that its legacy schema marks vol.Required, and a message that the command takes.
_REQUIRED = {
    (PREVIEW, "scan_id"): {"scan_id": "s1"},
    (APPLY, "scan_id"): {"scan_id": "s1", "map_id": "n1", "room": "Kitchen"},
    (APPLY, "map_id"): {"scan_id": "s1", "map_id": "n1", "room": "Kitchen"},
    (UNDO, "map_id"): {"map_id": "n1"},
    (HIDE, "map_id"): {"map_id": "n1"},
}


def test_each_of_the_four_commands_is_served_with_its_commands_name() -> None:
    for name in SERVED:
        assert name in commands.COMMANDS, name
        assert commands.COMMANDS[name].__module__ == "padspan_engine.scan_correct", name
        assert commands.COMMANDS[name].__name__ == name[len(P):], name
    assert len(set(SERVED)) == 4
    assert commands.scan_correct is S, "commands.py imports the module, so a start of the engine serves its commands"


def test_the_preview_is_the_one_read_among_them() -> None:
    assert PREVIEW in commands.READS and not (set(SERVED) - {PREVIEW}) & commands.READS


@pytest.mark.parametrize(("name", "field"), sorted(_REQUIRED), ids=[f"{n[len(P):]}-{f}" for n, f in sorted(_REQUIRED)])
@pytest.mark.parametrize("kind", ["absent", "other", "bool"])
async def test_a_required_field_that_is_absent_or_of_another_kind_is_refused(opened, tmp_path, name, field, kind) -> None:  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    msg = {k: v for k, v in _REQUIRED[(name, field)].items() if k != field}
    if kind != "absent":
        msg[field] = 5 if kind == "other" else True
    reply = await commands.run(engine, name, msg)
    assert (reply.ok, reply.code, reply.error) == (False, INVALID, f"the command needs the field {field}")


async def test_each_command_answers_with_a_full_message(opened, tmp_path) -> None:  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    for (name, _field), msg in _REQUIRED.items():
        reply = await commands.run(engine, name, dict(msg))
        assert reply.ok, (name, reply.code, reply.error)


async def test_each_write_takes_a_backup_of_its_stores_first(opened, tmp_path) -> None:  # noqa: F811
    from padspan_engine.const import (CALIBRATION_STORE_KEY, FABRIC_STORE_KEY, HOUSE3D_STORE_KEY, MAPS_STORE_KEY, MODEL_STORE_KEY,
                                      SUBZONES_STORE_KEY)

    from tests.engine.test_scan_correct import _CORNERS, _SCAN_AT
    from tests.engine.test_scan_correct_commands import _hand_apply, _measured_maps
    engine, mdl, ms, cal = await house(opened, tmp_path)
    assert (await apply(engine, outline="rectangle"))["ok"] is True
    assert (await undo(engine))["ok"] is True
    _measured_maps(mdl, ms)
    rv = mdl.map_transform("rv1")
    hand = {"with": "rv1", "pairs": [[_SCAN_AT(x, y), list(S._frac(rv, (1.3 + x, 1.3 + y)))] for x, y in _CORNERS]}  # noqa: SLF001
    assert (await _hand_apply(engine, hand))["ok"] is True
    every = [MODEL_STORE_KEY, FABRIC_STORE_KEY, MAPS_STORE_KEY, CALIBRATION_STORE_KEY, SUBZONES_STORE_KEY, HOUSE3D_STORE_KEY]
    asked = [(b["note"], b["store_keys"]) for b in backups(engine)]
    assert asked == [(f"Before correcting '{ms.get_map('n1')['name']}' from a room scan", every),
                     ("Before undoing a plan's correction from a room scan", every),
                     ("Before lining up the room scan 'Kitchen scan' with 'Robovac map'", [MODEL_STORE_KEY, MAPS_STORE_KEY, CALIBRATION_STORE_KEY])]


async def test_a_correction_and_its_undo_save_each_store_as_they_leave_it(opened, tmp_path, monkeypatch) -> None:  # noqa: F811
    """The last save of each store that a correction or its Undo writes holds that store as it is afterwards: the
    plan's placement and the ledger, the plan's record, and the calibration points."""
    import copy
    import json

    from padspan_engine.storage import stored
    engine, mdl, ms, cal = await house(opened, tmp_path)
    saved: dict = {}
    real = stored.Store.async_save

    async def _save(self, data):
        saved[self.key] = json.dumps(copy.deepcopy(data), sort_keys=True, default=str)
        return await real(self, data)

    monkeypatch.setattr(stored.Store, "async_save", _save)
    now = lambda store: json.dumps(store.data, sort_keys=True, default=str)  # noqa: E731
    assert (await apply(engine, outline="scanned"))["ok"] is True
    assert S.LEDGER in mdl.data
    for store in (mdl, ms, cal):
        assert saved.pop(store.store.key) == now(store), store.store.key
    assert (await undo(engine))["ok"] is True
    assert S.LEDGER not in mdl.data
    for store in (mdl, ms, cal):
        assert saved.pop(store.store.key) == now(store), store.store.key


async def test_a_correction_and_its_undo_drop_the_snapshot_cache(opened, tmp_path, monkeypatch) -> None:  # noqa: F811
    from padspan_engine import ws_common
    engine, mdl, ms, cal = await house(opened, tmp_path)
    dropped: list = []
    monkeypatch.setattr(ws_common, "_invalidate_snapshot_cache", lambda e: dropped.append(e))
    await preview(engine)
    assert dropped == [], "a preview is a read"
    assert (await apply(engine, outline="rectangle"))["ok"] is True
    assert dropped == [engine]
    assert (await undo(engine))["ok"] is True
    assert dropped == [engine, engine]


# ═══ the input `robots` ═════════════════════════════════════════════════════

def test_the_input_robots_is_a_kind_of_the_contract() -> None:
    assert "robots" in messages.INPUT_KINDS
    assert messages.ROBOTS_KEYS == ("robots",) and messages.ROBOT_KEYS == ("id", "link")
    assert messages.ROBOT_LINK_KEYS == ("map_id", "robot_map_id", "floor_id", "dock")


async def test_with_no_input_yet_no_robot_is_loaded(opened, tmp_path) -> None:  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    assert robot_links.loaded(engine) == []


async def test_the_input_keeps_the_robots_order_and_the_keys_of_a_link(opened, tmp_path) -> None:  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    inputs.apply(engine, "robots", {"robots": [
        {"id": "robot-2", "link": {"map_id": "rv2", "robot_map_id": "m-2", "floor_id": "main", "dock": [1, 2], "name": "Den robot", "token": "x"},
         "name": "Den robot"},
        {"id": 7, "link": {"map_id": "rv1"}},
        {"id": None, "link": "rv3"},
        "not an object",
        {"link": None}]})
    kept = engine.data["padspan_ha"][robot_links.ROBOTS]
    assert kept == [{"id": "robot-2", "link": {"map_id": "rv2", "robot_map_id": "m-2", "floor_id": "main", "dock": [1, 2]}},
                    {"id": "7", "link": {"map_id": "rv1"}},
                    {"id": "", "link": None},
                    {"id": "", "link": None}], "each other key dropped, a link that is no object is None"
    assert [vs.data["link"] for vs in robot_links.loaded(engine)] == [kept[0]["link"], {"map_id": "rv1"}, None, None]


async def test_a_new_input_replaces_the_last_one_whole(opened, tmp_path) -> None:  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    robots(engine, {"map_id": "rv1"}, {"map_id": "rv2"})
    robots(engine, {"map_id": "rv2"})
    assert [vs.data["link"] for vs in robot_links.loaded(engine)] == [{"map_id": "rv2"}]
    inputs.apply(engine, "robots", {"robots": "none"})
    assert robot_links.loaded(engine) == []


async def test_a_robots_linked_map_is_a_robot_map(opened, tmp_path) -> None:  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    assert "g1" not in S._robovac_maps(engine, ms)  # noqa: SLF001
    robots(engine, None, {"robot_map_id": "m-1"}, {"map_id": "g1"})
    assert "g1" in S._robovac_maps(engine, ms)  # noqa: SLF001
    robots(engine)
    assert "g1" not in S._robovac_maps(engine, ms)  # noqa: SLF001


async def test_map_ident_gives_the_robots_own_map_id(opened, tmp_path) -> None:  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    assert S.map_ident(engine, "g1", False)["robot_map_id"] is None
    robots(engine, {"map_id": "n1", "robot_map_id": "m-9"}, {"map_id": "g1"}, {"map_id": "g1", "robot_map_id": "m-7"})
    assert S.map_ident(engine, "g1", False)["robot_map_id"] == "m-7"
    assert S.map_ident(engine, "n1", False)["robot_map_id"] == "m-9"
    assert "placement" not in S.map_ident(engine, "g1", False) and "placement" in S.map_ident(engine, "g1", True)


# ═══ the legacy files ═════════════════════════════════════════════════════════

def _tree(name: str) -> ast.Module:
    return ast.parse((_LEGACY / name).read_text(encoding="utf-8"))


def _imported(tree: ast.Module, module: str) -> set[str]:
    return {alias.name for node in tree.body if isinstance(node, ast.ImportFrom) and node.module == module for alias in node.names}


def _bound(tree: ast.Module) -> set[str]:
    names = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    names |= {t.id for node in tree.body if isinstance(node, (ast.Assign, ast.AnnAssign))
              for t in ast.walk(node.targets[0] if isinstance(node, ast.Assign) else node.target) if isinstance(t, ast.Name)}
    return names


def _command_of(node: ast.AsyncFunctionDef) -> str | None:
    for dec in node.decorator_list:
        if isinstance(dec, ast.Call) and ast.unparse(dec.func) == "websocket_api.websocket_command":
            schema = dec.args[0]
            for key, value in zip(schema.keys, schema.values):
                if isinstance(key, ast.Constant) and key.value == "type":
                    return value.value
    return None


@pytest.mark.parametrize("name", SERVED)
def test_each_legacy_handler_keeps_its_schema_and_its_access_rule_and_forwards(name) -> None:
    funcs = {node.name: node for node in _tree("scan_correct.py").body if isinstance(node, ast.AsyncFunctionDef)}
    node = funcs["ws_" + name[len(P):]]
    assert _command_of(node) == name
    assert "websocket_api.require_admin" in [ast.unparse(d) for d in node.decorator_list]
    assert ast.get_docstring(node)
    body = list(node.body)[1:]
    assert [ast.unparse(s) for s in body] == ["await forward(hass, connection, msg)"]
    assert len(funcs) == 4


def test_each_legacy_file_imports_each_moved_constant_from_the_engines_file() -> None:
    for name, module, moved in (("scan_correct.py", "engine.padspan_engine.scan_correct", {"OUTLINES", "ROOMS_MAX"}),
                                ("plan_ai.py", "engine.padspan_engine.plan_ai_write", {"SCALE_AXES_AGREE"}),
                                ("telemetry.py", "engine.padspan_engine.report", {"SCAN_CORRECT_BANDS"})):
        tree = _tree(name)
        assert moved <= _imported(tree, module), name
        assert not moved & _bound(tree), name
    from padspan_engine import plan_ai_write, report
    assert plan_ai_write.SCALE_AXES_AGREE == 0.03 and S._axes_agree() == 0.03  # noqa: SLF001
    assert set(report.SCAN_CORRECT_BANDS) == {"rooms", "size", "stretch", "match", "miss"}
