
from __future__ import annotations

import asyncio
import copy
import math
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from padspan_engine.fabric_store import FabricStore
from padspan_engine.model_store import ROOM_HEIGHT_MAX_M, ModelStore, room_height


def _fab() -> FabricStore:
    f = FabricStore.__new__(FabricStore)
    f.engine = MagicMock()
    f.store = AsyncMock()
    f.store.async_save = AsyncMock()
    f.data = {"floors": {"g": {"committed": False, "rooms": {
        "Living": {"type": "poly", "floor_id": "g", "points_m": [[0, 0], [6, 0], [6, 8], [0, 8]]},
        "Kitchen": {"type": "poly", "floor_id": "g", "points_m": [[6, 0], [12, 0], [12, 8], [6, 8]]}}},
        "u": {"committed": False, "rooms": {
            "Gallery": {"type": "poly", "floor_id": "u", "points_m": [[6, 0], [12, 0], [12, 8], [6, 8]]}}}},
        "history": [], "scanner_positions_m": {}, "beacon_positions_m": {}, "rf_barriers_m": [], "light_positions_m": {}}
    return f


def _mdl() -> ModelStore:
    m = ModelStore.__new__(ModelStore)
    m.engine = MagicMock()
    m.store = AsyncMock()
    m.store.async_save = AsyncMock()
    m.data = {"floors": [{"id": "g", "name": "Ground", "level": 0, "floor_to_floor_m": 2.8},
                         {"id": "u", "name": "Upstairs", "level": 1}],
              "room_meta": {"Kitchen": {"floor_id": "g", "color": "#112233"}},
              "map_transforms": {}}
    m.fabric = _fab()
    return m


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


# ═══ the value ═══════════════════════════════════════════════════════════════

def test_a_height_is_a_finite_number_kept_in_range() -> None:
    assert room_height(5.6) == 5.6 and room_height(5) == 5.0 and room_height(5.60049) == 5.6
    assert room_height(0.4) == 1.5 and room_height(1e6) == ROOM_HEIGHT_MAX_M == 30.0 and room_height(30) == 30.0
    assert room_height(29.9) == 29.9 and room_height(100) == 30.0
    for bad in (None, True, False, "5.6", math.nan, math.inf, -math.inf, [5.6], {}):
        assert room_height(bad) is None, bad


# ═══ the other room_meta paths keep it ═══════════════════════════════════════

def test_model_update_keeps_a_height_it_was_not_sent() -> None:
    mdl = _mdl()
    mdl.data["room_meta"]["Kitchen"]["height_m"] = 5.6
    # The settings page's colour editor posts floor and colour only.
    _run(mdl.async_update(room_meta={"Kitchen": {"floor_id": "g", "color": "#445566"}}))
    assert mdl.room_meta()["Kitchen"] == {"floor_id": "g", "color": "#445566", "height_m": 5.6}
    _run(mdl.async_update(room_meta={"Kitchen": {"floor_id": "g", "color": "#445566", "height_m": 4.2}}))
    assert mdl.room_meta()["Kitchen"]["height_m"] == 4.2
    _run(mdl.async_update(room_meta={"Kitchen": {"floor_id": "g", "color": "#445566", "height_m": None}}))
    assert "height_m" not in mdl.room_meta()["Kitchen"]
    _run(mdl.async_update(room_meta={"Kitchen": {"floor_id": "g", "color": "#445566", "height_m": "x"}}))
    assert "height_m" not in mdl.room_meta()["Kitchen"], "a stray value is never kept"


def test_a_load_keeps_it_and_drops_a_stray_one() -> None:
    mdl = ModelStore.__new__(ModelStore)
    mdl.engine = MagicMock()
    mdl.store = AsyncMock()
    mdl.store.async_load = AsyncMock(return_value={
        "floors": [{"id": "main", "name": "Main"}],
        "room_meta": {"Living": {"floor_id": "main", "color": "#aabbcc", "height_m": 5.6},
                      "Den": {"floor_id": "main", "color": "#ccbbaa", "height_m": "tall"},
                      "Hall": {"floor_id": "main", "color": "#bbccaa"}}})
    mdl.store.async_save = AsyncMock()
    mdl.data = {}
    _run(mdl.async_setup())
    rm = mdl.room_meta()      # what model_get hands the panel, as it is
    assert rm["Living"] == {"floor_id": "main", "color": "#aabbcc", "height_m": 5.6}
    assert rm["Den"] == {"floor_id": "main", "color": "#ccbbaa"}
    assert rm["Hall"] == {"floor_id": "main", "color": "#bbccaa"}


# ═══ positioning: exactly as before ══════════════════════════════════════════

def test_floor_elevations_never_read_a_rooms_height() -> None:
    mdl = _mdl()
    before = mdl.floor_base_elevations_m()
    _run(mdl.async_set_room_height("Kitchen", 7.5))
    _run(mdl.async_set_room_height("Gallery", 2.0))
    assert mdl.floor_base_elevations_m() == before == {"g": 0.0, "u": 2.8}


def test_a_raise_survives_a_room_meta_save_that_leaves_it_out() -> None:
    from padspan_engine import model_store as MS
    assert MS.room_raise(0.75) == 0.75 and MS.room_raise(True) is None and MS.room_raise(float("nan")) is None
    e = MS._room_meta_entry("u", "#abcdef", None, 0.75)
    assert e == {"floor_id": "u", "color": "#abcdef", "floor_raise_m": 0.75}


# ═══ the house model's read hands it over (ws_model.model_get) ══════════════

def test_model_get_sends_room_meta_whole(tmp_path) -> None:
    """Each room's record goes out with each of its fields. With no model store the read gives no room."""
    from padspan_engine.const import DATA_MODEL, DOMAIN
    from padspan_engine.context import Engine
    from padspan_engine.storage import db
    from padspan_engine.ws_model import model_get
    mdl = _mdl()
    kitchen = {"floor_id": "g", "color": "#112233", "height_m": 5.6, "floor_raise_m": 0.75, "surface": "pavers_2ft", "space": "covered"}
    mdl.data["room_meta"] = {"Kitchen": dict(kitchen), "Living": {"floor_id": "g", "color": "#aabbcc"}}
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    try:
        engine = Engine(database=connection, data_dir=tmp_path / "data")
        engine.data[DOMAIN] = {DATA_MODEL: mdl}
        assert model_get(engine)["room_meta"] == {"Kitchen": kitchen, "Living": {"floor_id": "g", "color": "#aabbcc"}}
        engine.data[DOMAIN] = {}
        assert model_get(engine)["room_meta"] == {}
    finally:
        connection.close()


# ═══ model_update, the engine's command (ws_model.py) ════════════════════════

def test_the_command_model_update_saves_room_meta_alone_and_gives_the_stores_model() -> None:
    """New: the legacy build held no case that called the handler of `model_update`. The command gives the result of
    the store's own save, it keeps a height that it was not sent, it ignores `floors`, and no store is the legacy
    refusal."""
    from padspan_engine import commands
    from padspan_engine.const import DATA_MODEL, DOMAIN, NOT_LOADED_MESSAGE
    from padspan_engine.contract.messages import Reply
    mdl = _mdl()
    mdl.data["room_meta"]["Kitchen"]["height_m"] = 5.6
    engine = SimpleNamespace(data={DOMAIN: {DATA_MODEL: mdl}})
    reply = _run(commands.run(engine, "padspan_ha/model_update", {
        "room_meta": {"Kitchen": {"floor_id": "g", "color": "#445566"}}, "floors": [{"id": "x", "name": "Extra"}]}))
    assert reply.ok and reply.result == mdl.snapshot()
    assert reply.result["room_meta"]["Kitchen"] == {"floor_id": "g", "color": "#445566", "height_m": 5.6}
    assert [f["id"] for f in mdl.data["floors"]] == ["g", "u"], "floors come from Home Assistant, never from this command"
    assert mdl.store.async_save.await_count == 1
    assert _run(commands.run(engine, "padspan_ha/model_update", {})).ok
    assert mdl.room_meta()["Kitchen"]["color"] == "#445566", "no room_meta sent: none changed"
    assert _run(commands.run(SimpleNamespace(data={}), "padspan_ha/model_update", {"room_meta": {}})) == Reply(
        ok=False, error=NOT_LOADED_MESSAGE, code="no_model_store")


# ═══ room_height_set, the engine's command (ws_model.py) ═════════════════════
# The four cases below came from the legacy file tests/test_room_height.py. A legacy case sent its message through
# the command's schema, which stays with the bridge. A case here gives each field as that schema gave it: a number
# as a float, and the text "nan" as the float.

SET = "padspan_ha/room_height_set"
NOT_A_ROOM = "{room} is not a room on the map."


def _reply(mdl, msg):
    from padspan_engine import commands
    from padspan_engine.const import DATA_FABRIC, DATA_MODEL, DOMAIN
    engine = SimpleNamespace(data={DOMAIN: {DATA_MODEL: mdl, DATA_FABRIC: mdl.fabric}} if mdl is not None else {})
    return _run(commands.run(engine, SET, msg))


def _call(mdl, msg):
    reply = _reply(mdl, msg)
    return reply.result if reply.ok else {"error": reply.code}


def test_set_and_clear_a_rooms_height() -> None:
    mdl = _mdl()
    assert _call(mdl, {"room": "Kitchen", "height_m": 5.6}) == {"ok": True, "room": "Kitchen", "height_m": 5.6}
    assert mdl.room_meta()["Kitchen"] == {"floor_id": "g", "color": "#112233", "height_m": 5.6}
    assert mdl.store.async_save.await_count == 1
    assert _call(mdl, {"room": "Kitchen", "height_m": None})["height_m"] is None
    assert mdl.room_meta()["Kitchen"] == {"floor_id": "g", "color": "#112233"}, "cleared: the floor's again"


def test_a_drawn_room_with_no_meta_gets_one_on_its_fabric_floor() -> None:
    mdl = _mdl()
    assert _call(mdl, {"room": "Gallery", "height_m": None}) == {"ok": True, "room": "Gallery", "height_m": None}
    assert "Gallery" not in mdl.room_meta() and not mdl.store.async_save.await_count, "clearing nothing writes nothing"
    assert _call(mdl, {"room": "Gallery", "height_m": 99999.0})["height_m"] == ROOM_HEIGHT_MAX_M
    meta = mdl.room_meta()["Gallery"]
    assert meta["floor_id"] == "u" and meta["height_m"] == ROOM_HEIGHT_MAX_M and meta["color"].startswith("#")


def test_a_room_not_on_the_map_and_a_nan_are_refused() -> None:
    mdl = _mdl()
    before = copy.deepcopy(mdl.data)
    assert _call(mdl, {"room": "Nowhere", "height_m": 3.0}) == {"error": "not_found"}
    assert _call(mdl, {"room": "Kitchen", "height_m": math.nan}) == {"error": "invalid"}
    assert mdl.data == before and not mdl.store.async_save.await_count


def test_a_room_raised_above_its_floor_is_kept_beside_its_height_and_cleared_by_null() -> None:
    mdl = _mdl()
    assert _call(mdl, {"room": "Living"}) == {"error": "invalid"}, "neither a height nor a raise"
    assert _call(mdl, {"room": "Kitchen", "floor_raise_m": 0.75}) == {"ok": True, "room": "Kitchen", "floor_raise_m": 0.75}
    assert mdl.room_meta()["Kitchen"]["floor_raise_m"] == 0.75
    out = _call(mdl, {"room": "Kitchen", "height_m": 2.6})
    assert out["height_m"] == 2.6 and mdl.room_meta()["Kitchen"]["floor_raise_m"] == 0.75, "a height leaves the raise alone"
    assert _call(mdl, {"room": "Kitchen", "floor_raise_m": 9.0})["floor_raise_m"] == 3.0
    assert _call(mdl, {"room": "Kitchen", "floor_raise_m": -0.45})["floor_raise_m"] == -0.45, "a step-down room"
    assert _call(mdl, {"room": "Kitchen", "floor_raise_m": -4.0})["floor_raise_m"] == -1.5
    assert _call(mdl, {"room": "Kitchen", "floor_raise_m": -0.01})["floor_raise_m"] is None, "under 5 cm is level"
    assert "floor_raise_m" not in mdl.room_meta()["Kitchen"]


def test_each_refusal_keeps_the_legacy_code_and_sentence_and_a_named_room_keeps_its_template() -> None:
    """New: the legacy cases read a refusal's code alone. A refusal that names the room holds the sentence's template
    and the room beside the English sentence, as the legacy handler gave them to Home Assistant's send_error."""
    from padspan_engine.const import NOT_LOADED_MESSAGE
    from padspan_engine.contract.messages import Reply
    mdl = _mdl()
    assert _reply(None, {"room": "Kitchen", "height_m": 3.0}) == Reply(ok=False, error=NOT_LOADED_MESSAGE, code="no_model_store")
    assert _reply(mdl, {"room": "Kitchen"}) == Reply(
        ok=False, error="Nothing to change: give a height, a floor raise, a surface or a space.", code="invalid")
    assert _reply(mdl, {"room": "Kitchen", "floor_raise_m": math.inf}) == Reply(
        ok=False, error="The floor raise must be a number of metres, or empty.", code="invalid")
    assert _reply(mdl, {"room": "Kitchen", "height_m": math.nan}) == Reply(
        ok=False, error="The height must be a number of metres, or empty.", code="invalid")
    for field, value in (("height_m", 3.0), ("floor_raise_m", 0.5), ("surface", "pavers_2ft"), ("space", "open")):
        assert _reply(mdl, {"room": "Nowhere", field: value}) == Reply(
            ok=False, error="Nowhere is not a room on the map.", code="not_found", translation_key=NOT_A_ROOM,
            translation_placeholders={"room": "Nowhere"}), field
    assert _reply(mdl, {"height_m": 3.0}).code == "invalid_format", "the bridge's schema requires the room"


def test_a_surface_and_a_kind_of_space_are_set_and_a_room_on_an_outdoor_floor_takes_no_kind() -> None:
    """New: the legacy build held no case of `surface` or `space` through the handler."""
    from padspan_engine.contract.messages import Reply
    mdl = _mdl()
    mdl.data["room_meta"]["Deck"] = {"floor_id": "outside", "color": "#223344"}
    assert _call(mdl, {"room": "Kitchen", "surface": "pavers_2ft", "space": "covered"}) == {
        "ok": True, "room": "Kitchen", "surface": "pavers_2ft", "space": "covered"}
    assert mdl.room_meta()["Kitchen"] == {"floor_id": "g", "color": "#112233", "surface": "pavers_2ft", "space": "covered"}
    assert _call(mdl, {"room": "Kitchen", "surface": None, "space": None}) == {
        "ok": True, "room": "Kitchen", "surface": None, "space": None}
    assert mdl.room_meta()["Kitchen"] == {"floor_id": "g", "color": "#112233"}
    before = copy.deepcopy(mdl.data)
    assert _reply(mdl, {"room": "Deck", "space": "open"}) == Reply(
        ok=False, error="Deck is on an outdoor floor: it is outside ground.", code="invalid",
        translation_key="{room} is on an outdoor floor: it is outside ground.", translation_placeholders={"room": "Deck"})
    assert mdl.data == before
    # A surface is no kind of space, so the room on the outdoor floor takes one.
    assert _call(mdl, {"room": "Deck", "surface": "pavers_2ft"}) == {"ok": True, "room": "Deck", "surface": "pavers_2ft"}
