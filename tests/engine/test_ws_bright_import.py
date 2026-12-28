# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The PadSpan Bright import through the engine's two commands: padspan_ha/bright_import_status and
padspan_ha/bright_import (ws_bright_import.py, bright_import.py).

The ported cases came from the legacy file tests/test_bright_import.py and one from tests/test_room_walk.py. A legacy
case made a stand-in for Home Assistant, wrote each store as a file under `.storage`, and called `async_import` with a
stand-in for the legacy `_auto_backup`. A case here makes an engine on its own database with a config folder, writes
each Bright file in the form of a Home Assistant storage file, runs the command through `commands.run`, answers the
engine's request `auto_backup` itself, and reads each store back from the database. Each case keeps its legacy name
and each assertion about the engine's part.

What stays with the bridge: the licence keys and their keep rule, the tester record, the bridge's settings keys, and
the reload of the config entry. The engine's answer says "reloading", and the bridge reloads on it.
"""
from __future__ import annotations

import ast
import datetime as dt
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from padspan_engine import bright_import as BI
from padspan_engine import clock, commands
from padspan_engine.const import (DATA_FABRIC, DATA_HOUSE3D, DATA_MAPS, DATA_MODEL, DATA_SETTINGS, DOMAIN,
                                  FABRIC_STORE_KEY, HOUSE3D_STORE_KEY, MAPS_STORE_KEY, MODEL_STORE_KEY,
                                  SETTINGS_STORE_KEY)
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.storage import stored
from tests.engine.house3d_commands import database  # noqa: F401

STATUS, IMPORT = "padspan_ha/bright_import_status", "padspan_ha/bright_import"
ALL_KEYS = [FABRIC_STORE_KEY, MODEL_STORE_KEY, MAPS_STORE_KEY, SETTINGS_STORE_KEY, HOUSE3D_STORE_KEY]
_ROOT = Path(__file__).resolve().parents[2]
_ENGINE_DIR = _ROOT / "custom_components" / "padspan_ha" / "engine" / "padspan_engine"

_HOUSE_FABRIC = {
    "floors": {"main": {"rooms": {"Kitchen": {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]], "floor_id": "main"}}}},
    "light_positions_m": {"light.k": {"x_m": 1.0, "y_m": 1.5, "floor_id": "main"}},
    "rf_barriers_m": [{"id": "w1", "x1_m": 0, "y1_m": 0, "x2_m": 4, "y2_m": 0}],
    "history": [],
}
_HOUSE_MODEL = {"floors": [{"id": "main", "name": "Main", "level": 0}], "map_transforms": {"m1": {"scale": 1}}}
_HOUSE_MAPS = {"maps": [{"id": "m1", "name": "Main plan", "filename": "m1.png"}]}
_HOUSE_SETTINGS = {"light_shapes": {"light.k": "circle"}, "lights_hidden": ["light.x"], "lights_showcase": True}
_FURNITURE = {"schema": 1, "pieces": {"fur_1a2b3c4d": {"id": "fur_1a2b3c4d", "recipe": {"kind": "sofa"}},
                                      "fur_00000001": {"id": "fur_00000001", "recipe": {"kind": "bed"}}}}


def _engine(database, tmp_path, *, fabric=None, model=None, maps=None, settings=None, backup_id="bk_test") -> Engine:
    """An engine with a config folder, the four live stores of the legacy `_hass`, and a bridge that answers the
    request auto_backup with `backup_id`, or with no backup when it is None."""
    config = tmp_path / "config"
    config.mkdir(exist_ok=True)
    engine = Engine(database=database, data_dir=tmp_path / "data", config_dir=config)
    engine.data[DOMAIN] = {
        DATA_FABRIC: SimpleNamespace(data=fabric if fabric is not None else {"floors": {}, "history": []}),
        DATA_MODEL: SimpleNamespace(data=model if model is not None else {}),
        DATA_MAPS: SimpleNamespace(data=maps if maps is not None else {"maps": []}),
        DATA_SETTINGS: SimpleNamespace(data=settings if settings is not None else {}),
    }
    engine.bridge.handler = (lambda kind, data: messages.Result(ok=True, result=backup_id)) if backup_id else \
        (lambda kind, data: messages.Result(ok=False, error="no backup"))
    return engine


def _write_bright(engine: Engine, suffix: str, data) -> Path:
    p = engine.config_dir / ".storage" / f"padspan_bright.{suffix}"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"version": 1, "minor_version": 1, "key": f"padspan_bright.{suffix}", "data": data}),
                 encoding="utf-8")
    return p


async def _stored(engine: Engine, key: str):
    """What the database holds for a store, or None for a store that was never written."""
    return await stored.Store(engine.database, key).async_load()


def _backups(engine: Engine) -> list[dict]:
    return [request.data for request in engine.bridge.asked if request.type == "auto_backup"]


async def _status(engine: Engine) -> dict:
    reply = await commands.run(engine, STATUS, {})
    assert reply.ok, reply.error
    return reply.result


async def _import(engine: Engine) -> messages.Reply:
    return await commands.run(engine, IMPORT, {})


# ── the commands ─────────────────────────────────────────────────────────────

def test_both_commands_are_served_by_the_engines_file() -> None:
    for name in (STATUS, IMPORT):
        assert commands.COMMANDS[name].__module__ == "padspan_engine.ws_bright_import", name
        assert commands.COMMANDS[name].__name__ == name.split("/", 1)[1], name


def test_the_status_is_a_read_and_the_import_is_not() -> None:
    assert STATUS in commands.READS and IMPORT not in commands.READS


async def test_with_no_config_folder_there_are_no_bright_files(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    _write_bright(engine, "fabric", _HOUSE_FABRIC)
    engine.config_dir = None
    assert BI.bright_files(engine) == {}
    assert (await _status(engine))["available"] is False
    reply = await _import(engine)
    assert (reply.code, _backups(engine)) == ("nothing_to_import", [])


# ── the refusals ─────────────────────────────────────────────────────────────

async def test_nothing_to_import(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    reply = await _import(engine)
    assert (reply.ok, reply.code, reply.error) == (False, "nothing_to_import", "No PadSpan Bright data found on this Home Assistant.")
    assert await _stored(engine, FABRIC_STORE_KEY) is None and _backups(engine) == []
    st = await _status(engine)
    assert st == {"available": False, "files": [], "done_at": None, "target_has": [], "source": {}}


def test_a_bright_build_imports_nothing(database, tmp_path, monkeypatch) -> None:
    """In the generated edition BRIGHT_DOMAIN == DOMAIN: the importer is inert,
    even with files that would otherwise be its own source."""
    engine = _engine(database, tmp_path)
    _write_bright(engine, "fabric", _HOUSE_FABRIC)
    assert BI.bright_files(engine) == {"fabric": engine.config_dir / ".storage" / "padspan_bright.fabric"}
    monkeypatch.setattr(BI, "BRIGHT_DOMAIN", DOMAIN)
    assert BI.bright_files(engine) == {}


async def test_backup_first_and_no_backup_no_import(database, tmp_path) -> None:
    engine = _engine(database, tmp_path, backup_id=None)
    _write_bright(engine, "fabric", _HOUSE_FABRIC)
    reply = await _import(engine)
    assert (reply.ok, reply.code, reply.error) == (False, "backup_failed", "Could not take the safety backup — nothing was changed.")
    assert await _stored(engine, FABRIC_STORE_KEY) is None, "wrote without a backup"
    assert reply.result is None, "a refusal carries no answer that says reloading"


async def test_refuses_a_non_empty_target_and_says_what_it_found(database, tmp_path) -> None:
    live_fabric = {"floors": {"up": {"rooms": {"Loft": {"type": "poly", "points_m": [[0, 0], [1, 0], [1, 1]]}}}}}
    engine = _engine(database, tmp_path, fabric=live_fabric)
    _write_bright(engine, "fabric", _HOUSE_FABRIC)
    _write_bright(engine, "settings", _HOUSE_SETTINGS)
    reply = await _import(engine)
    assert (reply.ok, reply.code) == (False, "target_not_empty")
    assert reply.error == "This install already holds 1 floor, 1 room. Import only runs into an empty house — it never merges."
    # Backed up FIRST (the plan's order), then refused; nothing written.
    assert [b["store_keys"] for b in _backups(engine)] == [ALL_KEYS]   # Live Aboard's file is a house store too
    assert _backups(engine)[0]["note"] == "Before PadSpan Bright import" and _backups(engine)[0]["mark_absent"] is True
    assert await _stored(engine, FABRIC_STORE_KEY) is None and await _stored(engine, SETTINGS_STORE_KEY) is None
    res = await BI.async_import(engine, lambda e, note, keys: _async_value("bk_test"))
    assert res["target_has"] == ["1 floor", "1 room"]
    # And status says the same thing the button will.
    st = await _status(engine)
    assert st["available"] and st["target_has"] == ["1 floor", "1 room"] and st["done_at"] is None


async def _async_value(value):
    return value


async def test_a_settings_file_that_a_mapper_refuses_changes_nothing(database, tmp_path) -> None:
    """One transaction writes each store. Bright's settings file with a list for its data passes the legacy check of
    a storage file, and the settings mapper refuses it: no store changes, and none is marked as replaced."""
    engine = _engine(database, tmp_path, settings={"telemetry_enabled": True})
    await stored.Store(database, SETTINGS_STORE_KEY).async_save({"lights_showcase": False})
    _write_bright(engine, "fabric", _HOUSE_FABRIC)
    _write_bright(engine, "model", _HOUSE_MODEL)
    _write_bright(engine, "settings", ["not", "an", "object"])
    pictures = engine.config_dir / "padspan_bright" / "maps"
    pictures.mkdir(parents=True)
    (pictures / "m1.png").write_bytes(b"new-m1")
    reply = await _import(engine)
    assert (reply.ok, reply.code) == (False, "import_failed")
    assert reply.error == ("Could not store the PadSpan Bright house, because the settings store's data is no object. "
                           "Nothing was changed.")
    assert await _stored(engine, FABRIC_STORE_KEY) is None and await _stored(engine, MODEL_STORE_KEY) is None
    assert await _stored(engine, SETTINGS_STORE_KEY) == {"lights_showcase": False}
    assert not any(stored.is_replaced(database, key) for key in ALL_KEYS)
    assert not (engine.config_dir / "padspan_ha" / "maps").exists() and engine.counts == {}


# ── the import ───────────────────────────────────────────────────────────────

async def test_the_house_comes_across_and_the_entry_reloads(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    for suffix, data in (("fabric", _HOUSE_FABRIC), ("model", _HOUSE_MODEL),
                         ("maps", _HOUSE_MAPS), ("settings", _HOUSE_SETTINGS)):
        _write_bright(engine, suffix, data)
    img_dir = engine.config_dir / "www" / "padspan_bright" / "maps"
    img_dir.mkdir(parents=True)
    (img_dir / "m1.png").write_bytes(b"\x89PNG-fake")
    (img_dir / "notes.txt").write_text("not an image")
    reply = await _import(engine)
    assert reply.ok, reply.error
    assert reply.result == {"ok": True, "imported": ["fabric", "model", "maps", "settings"], "images": 1,
                            "backup_id": "bk_test", "reloading": True}
    # Store to store, verbatim.
    assert await _stored(engine, FABRIC_STORE_KEY) == _HOUSE_FABRIC
    assert await _stored(engine, MODEL_STORE_KEY) == _HOUSE_MODEL
    assert await _stored(engine, MAPS_STORE_KEY) == _HOUSE_MAPS
    settings = await _stored(engine, SETTINGS_STORE_KEY)
    assert settings["light_shapes"] == {"light.k": "circle"} and settings["lights_showcase"] is True
    assert settings[BI.DONE_KEY], "the receipt was not stamped"
    # The images, and only the images — into the private folder, not www/.
    assert (engine.config_dir / "padspan_ha" / "maps" / "m1.png").read_bytes() == b"\x89PNG-fake"
    assert not (engine.config_dir / "padspan_ha" / "maps" / "notes.txt").exists()
    assert not (engine.config_dir / "www" / "padspan_ha").exists()
    # The source is left where it was.
    assert (engine.config_dir / ".storage" / "padspan_bright.fabric").is_file()
    assert (img_dir / "m1.png").is_file()
    # Status is now a receipt: the live settings object is what status reads, and after the engine's next start it
    # holds the stored settings.
    engine.data[DOMAIN][DATA_SETTINGS].data = settings
    assert (await _status(engine))["done_at"] == settings[BI.DONE_KEY]


async def test_the_backup_asks_to_mark_an_absent_3d_file(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    _write_bright(engine, "fabric", _HOUSE_FABRIC)
    assert (await _import(engine)).ok
    assert _backups(engine) == [{"note": "Before PadSpan Bright import", "store_keys": ALL_KEYS, "mark_absent": True,
                                 "slot": None, "exact": False, "slot_keep": 1}]


async def test_the_receipt_is_the_engines_clock_to_the_second(database, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(clock, "utcnow", lambda: dt.datetime(2026, 1, 2, 3, 4, 5, 678000, tzinfo=dt.timezone.utc))
    engine = _engine(database, tmp_path)
    _write_bright(engine, "settings", dict(_HOUSE_SETTINGS))
    assert (await _import(engine)).ok
    assert (await _stored(engine, SETTINGS_STORE_KEY))[BI.DONE_KEY] == "2026-01-02T03:04:05+00:00"


@pytest.mark.parametrize("live,bright,done", [
    ({"trial_nudge_done": True, "first_seen_ts": 2_000.0}, {"first_seen_ts": 1_000.0}, True),
    ({"first_seen_ts": 1_000.0}, {"trial_nudge_done": True, "first_seen_ts": 2_000.0}, True),
    ({"trial_nudge_done": False, "first_seen_ts": 0}, {"first_seen_ts": 3_000.0}, False),
])
async def test_the_trial_answer_and_first_sighting_come_across_from_either_side(database, tmp_path, live, bright, done) -> None:
    """The engine's part of the legacy case: the card's answer, from either side (settings_store.seen_state_kept).
    first_seen_ts is a key of the bridge, so it never reaches the engine's store."""
    engine = _engine(database, tmp_path, settings=dict(live))
    _write_bright(engine, "settings", {**_HOUSE_SETTINGS, **bright})
    assert (await _import(engine)).ok
    s = await _stored(engine, SETTINGS_STORE_KEY)
    assert s["trial_nudge_done"] is done and "first_seen_ts" not in s, s


async def test_the_engines_keep_rules_apply_to_brights_settings(database, tmp_path) -> None:
    """The one-time stamp of the live install that the engine holds, the cards and the tips from either side, and a
    new install's pending switch to Live kept over Bright's default mode. The stamp atlas_default_v1_applied is a
    key of the bridge: the bridge's part of the import keeps it, and it never reaches the engine's store."""
    live = {"room_walk_default_v1_applied": True, "tips_enabled": False,
            "onboarding": {"live_first": "pending"}, "whatsnew_seen_version": "0.38.90"}
    engine = _engine(database, tmp_path, settings=live)
    _write_bright(engine, "settings", {"lights_showcase": True, "tips_enabled": True, "c4local_offer_done": True,
                                       "data_mode": "sample", "onboarding": {"first_room": "lt5m"},
                                       "whatsnew_seen_version": "0.38.80", "atlas_default_v1_applied": True})
    assert (await _import(engine)).ok
    s = await _stored(engine, SETTINGS_STORE_KEY)
    assert s["room_walk_default_v1_applied"] is True and "atlas_default_v1_applied" not in s
    assert s["tips_enabled"] is False and s["c4local_offer_done"] is True and s["trial_nudge_done"] is False
    assert s["onboarding"] == {"first_room": "lt5m", "live_first": "pending"}
    assert s["whatsnew_seen_version"] == "0.38.90" and s["lights_showcase"] is True


async def test_a_bright_import_keeps_the_stamp(database, tmp_path) -> None:
    """From tests/test_room_walk.py: the live install's stamp room_walk_default_v1_applied stays."""
    engine = _engine(database, tmp_path, settings={"room_walk_default_v1_applied": True})
    _write_bright(engine, "settings", {"lights_showcase": True})
    assert (await _import(engine)).ok
    s = await _stored(engine, SETTINGS_STORE_KEY)
    assert s["lights_showcase"] is True and s["room_walk_default_v1_applied"] is True


async def test_no_licence_key_and_no_bridge_key_reaches_the_engine(database, tmp_path, caplog) -> None:
    """Bright's licence keys, its tester record and the bridge's keys stay out of the engine's database, its answer
    and its log. The live licence key stays the bridge's to keep."""
    engine = _engine(database, tmp_path, settings={"forensics_license_key": "MADE-UP-KEY-LIVE"})
    bright = {**_HOUSE_SETTINGS, "forensics_license_key": "MADE-UP-KEY", "license_tier": "pro",
              "license_home_token": "MADE-UP-KEY-HOME", "tester_signup": {"id": "MADE-UP-KEY-TESTER"},
              "first_seen_ts": 1_000.0, "trial_end_week_done": True, "addon_report_seen": {"licence": "addon"}}
    _write_bright(engine, "settings", bright)
    caplog.set_level("DEBUG")
    reply = await _import(engine)
    assert reply.ok, reply.error
    s = await _stored(engine, SETTINGS_STORE_KEY)
    assert s["light_shapes"] == {"light.k": "circle"}
    for key in ("forensics_license_key", "license_tier", "license_home_token", "tester_signup", "first_seen_ts",
                "trial_end_week_done", "addon_report_seen"):
        assert key not in s, key
    dump = "\n".join(database.iterdump())
    assert "MADE-UP-KEY" not in dump and "license" not in dump
    assert "MADE-UP-KEY" not in json.dumps(reply.result) and "MADE-UP-KEY" not in caplog.text


async def test_the_settings_part_holds_the_engines_keys_alone(database, tmp_path, monkeypatch) -> None:
    """The first step after the read of Bright's settings file drops each bridge key and each licence key, before a
    keep rule reads the data and before the write."""
    parts_written: list[dict] = []
    real = stored.replace

    def _replace(connection, parts):
        parts_written.append(json.loads(json.dumps(parts)))
        return real(connection, parts)

    monkeypatch.setattr(stored, "replace", _replace)
    engine = _engine(database, tmp_path)
    _write_bright(engine, "settings", {"lights_showcase": True, "forensics_license_key": "MADE-UP-KEY",
                                       "licence_note": "MADE-UP-KEY", "tester_signup": {"id": "x"}, "first_seen_ts": 1.0})
    assert (await _import(engine)).ok
    settings_part = parts_written[0][SETTINGS_STORE_KEY]
    assert {"forensics_license_key", "licence_note", "tester_signup", "first_seen_ts"}.isdisjoint(settings_part)
    assert settings_part["lights_showcase"] is True


async def test_a_partial_bright_house_imports_what_exists(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    _write_bright(engine, "fabric", _HOUSE_FABRIC)
    reply = await _import(engine)
    assert reply.ok and reply.result["imported"] == ["fabric"] and reply.result["images"] == 0
    assert await _stored(engine, SETTINGS_STORE_KEY) is None


async def test_a_store_object_from_before_the_import_writes_nothing(database, tmp_path) -> None:
    """A store object of the running engine holds the content from before: its save after the import writes
    nothing, and the engine's next start reads the imported content (storage/stored.py, replace)."""
    engine = _engine(database, tmp_path)
    before = stored.Store(database, FABRIC_STORE_KEY)
    _write_bright(engine, "fabric", _HOUSE_FABRIC)
    assert (await _import(engine)).ok
    assert stored.is_replaced(database, FABRIC_STORE_KEY) and not stored.is_replaced(database, MODEL_STORE_KEY)
    await before.async_save({"floors": {"Den": {"rooms": {}}}, "history": []})
    assert await _stored(engine, FABRIC_STORE_KEY) == _HOUSE_FABRIC


@pytest.mark.parametrize("on", [True, False])
async def test_the_import_is_counted_while_the_report_is_on(database, tmp_path, on) -> None:
    engine = _engine(database, tmp_path, settings={"telemetry_enabled": on})
    _write_bright(engine, "fabric", _HOUSE_FABRIC)
    assert (await _import(engine)).ok
    assert engine.counts == ({"bright_import": 1} if on else {})


async def test_a_count_that_fails_fails_no_import(database, tmp_path, monkeypatch) -> None:
    from padspan_engine import quiet_errors, report

    def _broken(engine, event, n=1):
        raise RuntimeError("the counter choked")

    monkeypatch.setattr(report, "bump", _broken)
    before = quiet_errors.COUNTS.get("bright_import:import", 0)
    engine = _engine(database, tmp_path)
    _write_bright(engine, "fabric", _HOUSE_FABRIC)
    reply = await _import(engine)
    assert reply.ok and reply.result["reloading"] is True
    assert quiet_errors.COUNTS.get("bright_import:import", 0) == before + 1


# ── Live Aboard's file ───────────────────────────────────────────────────────

async def test_an_import_drops_the_stale_3d_house_store(database, tmp_path) -> None:
    """Live Aboard's store is loaded on first use and kept in memory, so an import that brings a 3D-house file must
    drop the cached one; the next use reads the imported store (house3d_store.async_get_store)."""
    imported = {"schema": 1, "pieces": {"fur_9": {"id": "fur_9", "recipe": {"kind": "bed"}}}}
    engine = _engine(database, tmp_path)
    _write_bright(engine, "house3d", imported)
    engine.data[DOMAIN][DATA_HOUSE3D] = SimpleNamespace(data={"schema": 1, "pieces": {}})   # stale
    reply = await _import(engine)
    assert reply.ok and "house3d" in reply.result["imported"], reply.error
    assert DATA_HOUSE3D not in engine.data[DOMAIN], "the stale copy is gone"
    assert await _stored(engine, HOUSE3D_STORE_KEY) == imported


async def test_an_import_keeps_what_this_house_shared_to_the_library(database, tmp_path) -> None:
    """A target with no furniture is empty, but the owner tokens of what it shared are the only way to withdraw
    those pieces: they stay (house3d_library.carried_over), and Bright's furniture comes in."""
    shared = {"prefix": "abcdef", "submissions": {"sub_abcdef0000000001": {
        "owner_token": "tok-made-up-0001", "library_id": "lib_000000000001"}}}
    engine = _engine(database, tmp_path)
    await stored.Store(database, HOUSE3D_STORE_KEY).async_save({
        "schema": 1, "pieces": {}, "library": {"terms_version": 1, **shared, "pending_shares": [
            {"submission_id": "sub_abcdef0000000001", "recipe": {"kind": "sofa"}}]}})
    imported = {"schema": 1, "pieces": {"fur_9": {"id": "fur_9", "recipe": {"kind": "bed"}}}, "library": {}}
    _write_bright(engine, "house3d", imported)
    reply = await _import(engine)
    assert reply.ok and "house3d" in reply.result["imported"], reply.error
    assert await _stored(engine, HOUSE3D_STORE_KEY) == {**imported, "library": {**shared, "pending_shares": []}}


async def test_furniture_alone_makes_the_target_not_empty_even_before_anything_loaded_it(database, tmp_path) -> None:
    """A house whose floors were deleted can still hold furniture: the import would put another house under it.
    Counted from the database when no one has loaded the 3D house yet; the status never loads it."""
    engine = _engine(database, tmp_path)
    _write_bright(engine, "fabric", _HOUSE_FABRIC)
    await stored.Store(database, HOUSE3D_STORE_KEY).async_save(_FURNITURE)
    st = await _status(engine)
    assert st["target_has"] == ["2 pieces of furniture"]
    assert DATA_HOUSE3D not in engine.data[DOMAIN], "the status reads the store; it never loads it"
    reply = await _import(engine)
    assert (reply.ok, reply.code) == (False, "target_not_empty")
    assert reply.error == "This install already holds 2 pieces of furniture. Import only runs into an empty house — it never merges."
    assert await _stored(engine, FABRIC_STORE_KEY) is None and await _stored(engine, HOUSE3D_STORE_KEY) == _FURNITURE
    engine.data[DOMAIN][DATA_HOUSE3D] = SimpleNamespace(data={"schema": 1, "pieces": {}})   # loaded and since emptied
    assert (await _status(engine))["target_has"] == [], "a loaded store is the truth, not the database"


async def test_the_status_says_how_much_furniture_bright_brings(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    _write_bright(engine, "fabric", _HOUSE_FABRIC)
    _write_bright(engine, "house3d", _FURNITURE)
    st = await _status(engine)
    assert st == {"available": True, "files": ["fabric", "house3d"], "done_at": None, "target_has": [],
                  "source": {"has": ["1 floor", "1 room", "1 placed light", "1 wall", "2 pieces of furniture"]}}
    reply = await _import(engine)
    assert reply.ok and await _stored(engine, HOUSE3D_STORE_KEY) == _FURNITURE


# ── the map pictures ─────────────────────────────────────────────────────────

async def test_images_come_from_bright_s_new_folder_and_its_old_one(database, tmp_path) -> None:
    """Bright 0.38.143+ keeps its images in <config>/padspan_bright/maps; an older Bright still has them under
    www/. Both are read, and where the two hold the same name the newer folder's copy is the one that comes across."""
    engine = _engine(database, tmp_path)
    _write_bright(engine, "maps", _HOUSE_MAPS)
    new_dir = engine.config_dir / "padspan_bright" / "maps"
    old_dir = engine.config_dir / "www" / "padspan_bright" / "maps"
    new_dir.mkdir(parents=True)
    old_dir.mkdir(parents=True)
    (new_dir / "m1.png").write_bytes(b"new-m1")
    (old_dir / "m1.png").write_bytes(b"old-m1")
    (old_dir / "m2.png").write_bytes(b"old-m2")
    reply = await _import(engine)
    assert reply.ok, reply.error
    assert reply.result["images"] == 2
    dst = engine.config_dir / "padspan_ha" / "maps"
    assert (dst / "m1.png").read_bytes() == b"new-m1"
    assert (dst / "m2.png").read_bytes() == b"old-m2"


# ── the engine's files ───────────────────────────────────────────────────────

def test_the_house_stores_hold_live_aboards_file() -> None:
    """From tests/test_house3d_store.py::test_registered_for_backup_restore_bright_import_and_the_labels."""
    assert ("house3d", HOUSE3D_STORE_KEY) in BI.HOUSE_STORES
    assert [key for _, key in BI.HOUSE_STORES] == ALL_KEYS


_DISK = {"resolve", "exists", "is_dir", "iterdir", "is_file", "mkdir", "rmdir", "read_bytes", "write_bytes",
         "read_text", "write_text", "unlink", "stat", "glob", "rglob"}


@pytest.mark.parametrize("name", ["bright_import.py", "ws_bright_import.py"])
def test_the_engines_files_touch_no_disk_on_the_loop(name) -> None:
    """The rule of tests/test_no_disk_io_on_loop.py, which holds it for the legacy bright_import.py."""
    found: list[str] = []

    def walk(node: ast.AST, fn: str | None) -> None:
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.Lambda)):
                continue
            if isinstance(ch, ast.AsyncFunctionDef):
                walk(ch, ch.name)
                continue
            if fn and isinstance(ch, ast.Call) and isinstance(ch.func, ast.Attribute) and ch.func.attr in _DISK:
                found.append(f"{name}:{ch.lineno} {fn}() calls .{ch.func.attr}()")
            walk(ch, fn)

    walk(ast.parse((_ENGINE_DIR / name).read_text(encoding="utf-8")), None)
    assert found == []
