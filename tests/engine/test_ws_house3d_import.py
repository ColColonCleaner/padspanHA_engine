# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard's import preview as a command of the engine's side (ws_house3d_import.py).

The cases came from the legacy files tests/test_house3d_import.py and tests/test_addon_gates.py, which called the
websocket handler with a connection and a stand-in for Home Assistant's store. A case here calls the command through
`commands.run` on the engine's database, and it asserts on the reply what the legacy case asserted on the connection.
A legacy case gave the settings a licence key. The engine holds no key, so its case gives the engine the bridge's
answer in the input `features`. The last case is new, and its docstring says so.

Held with the bridge, in the legacy file: the command's schema, its place in the registration, and that a user who
is no administrator may send it.
"""
from __future__ import annotations

import base64
import copy
import json
from types import SimpleNamespace

import pytest

from padspan_engine import commands, licence
from padspan_engine import quiet_errors as Q
from padspan_engine import ws_floorplan_import as WFI
from padspan_engine import ws_house3d as W3
from padspan_engine import ws_house3d_import as WI
from padspan_engine.const import DATA_FABRIC, DATA_HOUSE3D, DATA_MODEL, DATA_SETTINGS, DOMAIN, HOUSE3D_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.storage import db, stored
from tests.engine.test_roomplan_import import _bytes, _room
from tests.engine.test_sh3d_furniture import _FURNISHED, _ROOMS, _home, _make_sh3d

PREVIEW = "padspan_ha/house3d_import_preview"
PRO = {"tier": "pro", "addons": list(licence.ADDONS)}


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


_FILE = _b64(_make_sh3d(_home(_ROOMS + _FURNISHED)))


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _engine(database, tmp_path, answer: dict | None = PRO, **settings) -> Engine:
    """An engine with Live Aboard on, `settings` over that, and the bridge's licence answer `answer`."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data={"atlas_3d_enabled": True, **settings})}
    if answer is not None:
        licence.take_input(engine, answer)
    return engine


async def _preview(engine: Engine, b64: str = _FILE, **more) -> messages.Reply:
    return await commands.run(engine, PREVIEW, {"sh3d_base64": b64, **more})


def _result(reply: messages.Reply):
    assert reply.ok, f"the command sent no result; error={reply.code}: {reply.error}"
    return reply.result


def _refused(reply: messages.Reply) -> tuple[str, str]:
    assert not reply.ok, f"the command sent a result: {reply.result}"
    return reply.code, reply.error


def _written(engine: Engine) -> int:
    """How many stores the engine's database holds."""
    return engine.database.execute("SELECT COUNT(*) FROM json_rows").fetchone()[0]


# ═══ refused, and nothing touched ═════════════════════════════════════════════

async def test_refused_while_off_and_nothing_is_read_or_written(database, tmp_path) -> None:
    engine = _engine(database, tmp_path, atlas_3d_enabled=False)
    assert _refused(await _preview(engine)) == (W3.OFF_CODE, W3.OFF_MESSAGE)
    assert _written(engine) == 0 and DATA_HOUSE3D not in engine.data[DOMAIN]


@pytest.mark.parametrize("answer", [None, {"tier": "free", "addons": []}, {"tier": "bright", "addons": []}])
async def test_below_pro_it_is_as_if_off_whatever_the_switch_says(database, tmp_path, answer) -> None:
    engine = _engine(database, tmp_path, answer=answer)
    code, message = _refused(await _preview(engine))
    assert code == W3.OFF_CODE and "Pro" in message and "padspan.traks.ca" in message
    assert _written(engine) == 0


async def test_at_pro_the_preview_gives_the_files_candidates(database, tmp_path) -> None:
    out = _result(await _preview(_engine(database, tmp_path)))
    assert len(out["pieces"]) == 5 and len(out["openings"]) == 2


# ═══ the room import's upload mechanism and limits ════════════════════════════

async def test_the_room_imports_upload_limit_and_field(database, tmp_path) -> None:
    assert WI.MAX_SH3D_BYTES is WFI.MAX_SH3D_BYTES == 10 * 1024 * 1024
    reply = await _preview(_engine(database, tmp_path), "A" * ((10 * 1024 * 1024 * 4) // 3 + 8))
    code, message = _refused(reply)
    assert code == "upload_too_large" and "10 MB" in message
    assert (reply.translation_key, reply.translation_placeholders) == ("File exceeds the {mb} MB limit", {"mb": 10})


@pytest.mark.parametrize("b64,code,words", [
    ("not base64!!", "bad_base64", "decode"),
    (_b64(b"not a zip at all"), "parse_failed", "not a ZIP"),
    (_b64(_make_sh3d('<?xml version="1.0"?><!DOCTYPE home [<!ENTITY a "a">]><home/>')), "parse_failed", "DOCTYPE"),
    (_b64(_make_sh3d("<home><pieceOfFurniture")), "parse_failed", "not valid XML"),
    ("", "parse_failed", "not a ZIP"),
# Named ids: a ZIP made here carries the clock in its header, and xdist
# workers that collect a second apart refuse to run differing test names.
], ids=["not_base64", "not_a_zip", "doctype", "bad_xml", "empty"])
async def test_what_cannot_be_read_is_said_plainly_and_nothing_is_written(database, tmp_path, b64, code, words) -> None:
    engine = _engine(database, tmp_path)
    got, message = _refused(await _preview(engine, b64))
    assert got == code and words in message, (got, message)
    assert _written(engine) == 0
    # A text that is no base64 is counted under the command's quiet error site, and no other fault is.
    assert Q.COUNTS["ws_house3d_import:preview_base64"] == (1 if code == "bad_base64" else 0)


# ═══ it writes nothing ════════════════════════════════════════════════════════

async def test_the_preview_writes_nothing_and_reads_nothing_but_the_upload(database, tmp_path) -> None:
    """Declining the preview writes nothing because the preview itself never writes: the 3D file keeps its row, the
    live map is unchanged, and the 3D file is not even loaded."""
    engine = _engine(database, tmp_path)
    await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_save({"schema": 1, "pieces": {}, "openings": {"win_5e6f7a8b": {
        "kind": "window", "floor_id": "main", "a_m": [2.1, -9.23], "b_m": [3.3, -9.23], "sill_m": 0.9, "head_m": 2.1}}})
    rows = engine.database.execute("SELECT name, data, updated_at FROM json_rows ORDER BY name").fetchall()
    live = {DATA_MODEL: {"light_positions_m": {"light.kitchen": {"x_m": 1.0}}}, DATA_FABRIC: {"rf_barriers_m": []}}
    for key, value in live.items():
        engine.data[DOMAIN][key] = copy.deepcopy(value)
    for _ in range(3):
        assert len(_result(await _preview(engine))["pieces"]) == 5
    assert engine.database.execute("SELECT name, data, updated_at FROM json_rows ORDER BY name").fetchall() == rows
    for key, value in live.items():
        assert engine.data[DOMAIN][key] == value, key
    assert DATA_HOUSE3D not in engine.data[DOMAIN], "the 3D file is never loaded by a preview"


async def test_the_answer_is_plain_json(database, tmp_path) -> None:
    out = _result(await _preview(_engine(database, tmp_path)))
    assert json.loads(json.dumps(out)) == out


# ═══ a RoomPlan scan ══════════════════════════════════════════════════════════

async def test_a_roomplan_scan_is_refused_while_roomplan_import_is_off(database, tmp_path) -> None:
    engine = _engine(database, tmp_path, roomplan_import_enabled=False)
    code, message = _refused(await _preview(engine, _b64(_bytes(_room())), format="roomplan"))
    assert (code, message) == (WFI.ROOMPLAN_OFF_CODE, "RoomPlan import is off (Settings -> Features)")
    # With the setting on, the scan's candidates come.
    engine = _engine(database, tmp_path, roomplan_import_enabled=True)
    out = _result(await _preview(engine, _b64(_bytes(_room())), format="roomplan"))
    assert set(out) == {"levels", "pieces", "openings", "report"}


@pytest.mark.parametrize("answer, roomplan, sh3d", [
    (PRO, True, True),
    ({"tier": "free", "addons": ["maps"]}, True, False),
    ({"tier": "free", "addons": ["audio"]}, False, False),
    ({"tier": "free", "addons": []}, False, False),
])
async def test_a_scan_into_the_3d_house_is_maps_a_design_file_stays_pro(database, tmp_path, answer, roomplan, sh3d) -> None:
    """A RoomPlan scan's doors, windows, furniture and stairs into the 3D house: Pro or maps. A .sh3d (a design
    program's file, not a scan) stays the 3D house's own, Pro."""
    engine = _engine(database, tmp_path, answer=answer)

    async def ask(fmt: str) -> bool:
        reply = await (_preview(engine) if fmt == "sh3d" else _preview(engine, "e30=", format="roomplan"))
        return reply.code != W3.OFF_CODE
    assert await ask("roomplan") is roomplan and await ask("sh3d") is sh3d


def test_the_furniture_of_a_scanned_plan_stands_where_the_plan_stands_now(database, tmp_path) -> None:
    """New, for scan_pieces on the engine's object table. The legacy case goes through the command that makes a
    scanned plan, which is not in the engine yet. Each piece comes from its plan's place at the read: the plan's
    fractions through the model's transform, and the plan's turn added to the piece's own."""
    engine = _engine(database, tmp_path)
    assert WI.scan_pieces(engine) == {}, "no maps store and no model: nothing"
    table = {"recipe": {"kind": "table", "width_m": 1.2, "depth_m": 0.8, "height_m": 0.75}, "at": [0.5, 0.5], "label": "Table",
             "rotation": 350.0}
    guessed = {"recipe": {"kind": "bed", "width_m": 1.6, "depth_m": 2.0, "height_m": 0.55}, "at": [0.25, 0.75], "height_guessed": True}
    maps = [{"id": "m1", "kind": "scan", "floor_id": "upper", "scan": {"furniture": [table, guessed]}},
            {"id": "m2", "kind": "scan", "scan": {"furniture": [table]}},                 # a scan with no transform
            {"id": "m3", "kind": "picture", "scan": {"furniture": [table]}},              # no scanned plan
            {"id": "m4", "kind": "scan", "scan": {"furniture": [dict(table, at=[9.0, 9.0])]}}]   # a place off the plan
    # Each plan but m2 has a place in the house, so the picture m3 is left out for its kind alone.
    where = {"m1": (10.0, -4.0, 4.0, 3.0), "m3": (0.0, 0.0, 4.0, 3.0), "m4": (0.0, 0.0, 4.0, 3.0)}

    def _metres(fx: float, fy: float, map_id: str):
        x0, y0, across, down = where[map_id]
        return None if fx > 1 or fy > 1 else (x0 + fx * across, y0 + fy * down)

    engine.data[DOMAIN]["maps"] = SimpleNamespace(list_maps=lambda: maps)
    engine.data[DOMAIN][DATA_MODEL] = SimpleNamespace(
        map_transform=lambda map_id: {"rotation_rad": 0.3490658503988659} if map_id in where else None,   # 20 degrees
        map_frac_to_metres=_metres)
    got = WI.scan_pieces(engine)
    assert list(got) == ["scan_m1_0", "scan_m1_1"]
    one = got["scan_m1_0"]
    assert (one["x_m"], one["y_m"], one["floor_id"], one["origin"], one["label"]) == (12.0, -2.5, "upper", "scan", "Table")
    assert one["rotation"] == 10.0, "350 degrees and the plan's 20 are 10"
    assert one["recipe"] == table["recipe"] and "height_guessed" not in one and one["z_m"] == 0.0
    two = got["scan_m1_1"]
    assert (two["x_m"], two["y_m"], two["label"], two["rotation"]) == (11.0, -1.75, "", 20.0) and two["height_guessed"] is True
    # The plan moved: its furniture with it, worked out at the read.
    where["m1"] = (0.0, 0.0, 4.0, 3.0)
    assert (WI.scan_pieces(engine)["scan_m1_0"]["x_m"], WI.scan_pieces(engine)["scan_m1_0"]["y_m"]) == (2.0, 1.5)


async def test_a_command_with_no_format_is_a_design_file(database, tmp_path) -> None:
    """New: the bridge's schema gives `format` the value sh3d when the command holds none. The engine reads a
    command with no format the same way, so the add-on maps alone does not open it."""
    engine = _engine(database, tmp_path, answer={"tier": "free", "addons": ["maps"]}, roomplan_import_enabled=True)
    assert _refused(await _preview(engine))[0] == W3.OFF_CODE
    assert _refused(await _preview(engine, format="sh3d"))[0] == W3.OFF_CODE
    assert (await _preview(engine, _b64(_bytes(_room())), format="roomplan")).ok
