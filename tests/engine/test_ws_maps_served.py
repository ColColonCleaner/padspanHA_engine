# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine serves twelve commands of the floor plans (ws_maps.py), each one refuses a required field that it does
not get, and the legacy file forwards each of them. Each case here is new.

The bridge checks each command's schema before it forwards the command, so these cases hold what the engine adds. A
field that the legacy schema marks `vol.Required` (map_id of maps_scale_measure and maps_scale_nudge_end, across and
down of maps_blank_create, map_id and ref_map_id of maps_fit_suggest, file_base64 of maps_scan_create) is read with
`field_of`, and its absence or a wrong kind answers `invalid_format`. A field that the legacy schema names with no
marker, or with `vol.Optional`, is read as the legacy handler read it.

Two handlers stay in the legacy file with their own body, because each signs the picture links with the bridge's
map_image_view. The engine serves no maps_list: the topic `maps` replaces that read. The engine serves maps_image_urls
with its own part, the unsigned path of each picture (tests/engine/test_ws_maps_image_urls.py).

Two cases hold rules that legacy cases hold on the text of the legacy ws_maps.py, for the engine's file now:
tests/test_no_disk_io_on_loop.py (no disk call on the loop) and tests/test_fabric_store.py (no implicit spatial
write).
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from padspan_engine import commands
from padspan_engine.command_registry import INVALID

from tests.engine.ws_maps_commands import (BLANK_CREATE, FIT, IN_PART, NUDGE_END, P, SCALE_MEASURE, SCAN_CREATE,  # noqa: F401
                                           SERVED, STAYING, house, opened, put_map)

_ROOT = Path(__file__).resolve().parents[2]
_LEGACY = _ROOT / "custom_components" / "padspan_ha" / "ws_maps.py"
_ENGINE = _ROOT / "custom_components" / "padspan_ha" / "engine" / "padspan_engine" / "ws_maps.py"
# The commands whose legacy schema marks a field vol.Required, with that field and a message that the command takes.
_REQUIRED = {
    (SCALE_MEASURE, "map_id"): {"map_id": "n1", "measures": []},
    (BLANK_CREATE, "across"): {"name": "Den", "across": "5 m", "down": "4 m"},
    (BLANK_CREATE, "down"): {"name": "Den", "across": "5 m", "down": "4 m"},
    (NUDGE_END, "map_id"): {"map_id": "n1"},
    (FIT, "map_id"): {"map_id": "n1", "ref_map_id": "ref"},
    (FIT, "ref_map_id"): {"map_id": "n1", "ref_map_id": "ref"},
    (SCAN_CREATE, "file_base64"): {"floor_id": "main", "file_base64": "bm90IGEgc2Nhbg==", "name": ""},
}
_DISK = {"resolve", "exists", "is_dir", "iterdir", "is_file", "mkdir", "rmdir", "read_bytes", "write_bytes",
         "read_text", "write_text", "unlink", "stat", "glob", "rglob"}


def test_each_of_the_twelve_commands_is_served_with_its_commands_name() -> None:
    for name in SERVED:
        assert name in commands.COMMANDS, name
        assert commands.COMMANDS[name].__module__ == "padspan_engine.ws_maps", name
        assert commands.COMMANDS[name].__name__ == name[len(P):], name
    assert len(set(SERVED)) == 12


def test_the_read_that_the_topic_replaces_is_not_served() -> None:
    assert STAYING == (P + "maps_list",)
    for name in STAYING:
        assert name not in commands.COMMANDS, name


def test_the_command_of_the_picture_links_is_served_with_the_engines_part() -> None:
    assert IN_PART == (P + "maps_image_urls",)
    for name in IN_PART:
        assert commands.COMMANDS[name].__module__ == "padspan_engine.ws_maps", name
        assert commands.COMMANDS[name].__name__ == name[len(P):], name
        assert name in commands.READS, name


def test_the_fit_is_the_one_read_among_them() -> None:
    assert FIT in commands.READS and not (set(SERVED) - {FIT}) & commands.READS


@pytest.mark.parametrize(("name", "field"), sorted(_REQUIRED), ids=[f"{n[len(P):]}-{f}" for n, f in sorted(_REQUIRED)])
@pytest.mark.parametrize("kind", ["absent", "other", "bool"])
async def test_a_required_field_that_is_absent_or_of_another_kind_is_refused(house, name, field, kind) -> None:
    put_map(house, {"id": "n1", "scale_nudge": True})
    msg = {k: v for k, v in _REQUIRED[(name, field)].items() if k != field}
    if kind != "absent":
        msg[field] = 5 if kind == "other" else True
    reply = await commands.run(house, name, msg)
    assert (reply.ok, reply.code, reply.error) == (False, INVALID, f"the command needs the field {field}")


# ═══ the engine's file ═══════════════════════════════════════════════════════

def _direct_disk_calls(path: Path) -> list[str]:
    """Each call of a path method in an `async def`, outside a nested plain function or lambda."""
    found: list[str] = []

    def walk(node: ast.AST, fn: str | None) -> None:
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.Lambda)):
                continue
            if isinstance(ch, ast.AsyncFunctionDef):
                walk(ch, ch.name)
                continue
            if fn and isinstance(ch, ast.Call) and isinstance(ch.func, ast.Attribute) and ch.func.attr in _DISK:
                found.append(f"{path.name}:{ch.lineno} {fn}() calls .{ch.func.attr}()")
            walk(ch, fn)

    walk(ast.parse(path.read_text(encoding="utf-8")), None)
    return found


def test_the_engines_handlers_touch_no_disk_on_the_loop() -> None:
    """The rule of tests/test_no_disk_io_on_loop.py, on the engine's file."""
    assert _direct_disk_calls(_ENGINE) == []


def test_the_engines_handlers_write_no_spatial_fabric_from_a_plan() -> None:
    """The rule of tests/test_fabric_store.py::test_no_implicit_spatial_write_path_survives, on the engine's file."""
    assert "async_sync_spatial_from_map(" not in _ENGINE.read_text(encoding="utf-8")


# ═══ the legacy file ═════════════════════════════════════════════════════════

def _legacy_functions() -> dict[str, ast.AsyncFunctionDef]:
    tree = ast.parse(_LEGACY.read_text(encoding="utf-8"))
    return {node.name: node for node in tree.body if isinstance(node, ast.AsyncFunctionDef)}


def _body_without_docstring(node: ast.AsyncFunctionDef) -> list[ast.stmt]:
    body = list(node.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    return body


def _command_of(node: ast.AsyncFunctionDef) -> str | None:
    for dec in node.decorator_list:
        if isinstance(dec, ast.Call) and ast.unparse(dec.func) == "websocket_api.websocket_command":
            schema = dec.args[0]
            for key, value in zip(schema.keys, schema.values):
                if isinstance(key, ast.Constant) and key.value == "type":
                    return value.value
    return None


@pytest.mark.parametrize("name", SERVED)
def test_each_legacy_handler_keeps_its_schema_and_forwards(name) -> None:
    node = _legacy_functions()["ws_" + name[len(P):]]
    assert _command_of(node) == name
    assert ast.get_docstring(node)
    assert [ast.unparse(s) for s in _body_without_docstring(node)] == ["await forward(hass, connection, msg)"]


@pytest.mark.parametrize("name", (*STAYING, *IN_PART))
def test_each_handler_that_stays_holds_its_own_body(name) -> None:
    node = _legacy_functions()["ws_" + name[len(P):]]
    assert _command_of(node) == name
    text = [ast.unparse(s) for s in _body_without_docstring(node)]
    assert "await forward(hass, connection, msg)" not in text and len(text) >= 3
    assert any("connection.send_result" in ast.unparse(s) for s in ast.walk(node) if isinstance(s, ast.Expr))


_FROM_ENGINE = {"_forget_placement", "_note_map_deleted", "BLANK_WORDS", "async_add_blank_floor",
                # The limits, the sentences and the refusal class of maps_scan_create.
                "_TooBig", "SCAN_MAX_B64", "SCAN_WORDS", "SCAN_NAMES", "SCAN_MAX_M", "SCAN_MAX_WALLS", "SCAN_MAX_OBJECTS",
                "SCAN_CORNER_M"}


def test_the_legacy_file_imports_each_moved_name_from_the_engine() -> None:
    tree = ast.parse(_LEGACY.read_text(encoding="utf-8"))
    imported = {alias.name for node in tree.body if isinstance(node, ast.ImportFrom)
                and node.module == "engine.padspan_engine.ws_maps" for alias in node.names}
    assert imported == _FROM_ENGINE
    bound = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    bound |= {t.id for node in tree.body if isinstance(node, (ast.Assign, ast.AnnAssign))
              for t in ast.walk(node.targets[0] if isinstance(node, ast.Assign) else node.target) if isinstance(t, ast.Name)}
    assert not imported & bound
    engine_tree = ast.parse(_ENGINE.read_text(encoding="utf-8"))
    engine_bound = {node.name for node in engine_tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    engine_bound |= {t.id for node in engine_tree.body if isinstance(node, (ast.Assign, ast.AnnAssign))
                     for t in ast.walk(node.targets[0] if isinstance(node, ast.Assign) else node.target) if isinstance(t, ast.Name)}
    assert _FROM_ENGINE <= engine_bound


def test_the_moved_limits_and_sentences_are_the_engines_own_objects() -> None:
    """New. The scan limit and the sentence of a layered file too big stay one object each, shared with
    plan_file_import, and the other limits keep their values."""
    from padspan_engine import plan_file_import as PF
    from padspan_engine import ws_maps as WM
    assert WM.SCAN_MAX_WALLS is PF.MAX_WALLS and WM.SCAN_WORDS["too_big"] is PF.TOO_BIG
    assert (WM.SCAN_MAX_B64, WM.SCAN_MAX_M, WM.SCAN_MAX_OBJECTS, WM.SCAN_CORNER_M) == (3_800_000, 200.0, 2000, 0.35)
    assert issubclass(WM._TooBig, Exception)
