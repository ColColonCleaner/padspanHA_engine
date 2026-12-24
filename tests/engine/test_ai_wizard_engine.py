# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The record of the room drawing helper in the engine, and two bands of the usage report's words.

The engine's ai_wizard.py holds the rules of the setting `ai_map_wizard`: what the record may hold, what one act
changes, and the write. The engine's report.py holds the report's words that an engine rule needs for a count. The first two cases came from the legacy file tests/test_ai_wizard.py, where they are lines of longer
cases that also test the bridge's offer. The other cases are new, and each docstring says so.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from padspan_engine import ai_wizard as W
from padspan_engine import report
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.settings_store import SettingsStore
from padspan_engine.storage import db, stored

_NOW = 1796040000.0
_PLACED = {"02:00:00:5A:5A:01": [1.5, 2.0, 2.4, "ground"]}


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def test_a_step_seen_again_on_another_page_load_is_a_struggle() -> None:
    today = date.fromtimestamp(_NOW)
    w = W.mark({}, "step_seen", _NOW, today, step="scale", page="p1")
    assert w == {"seen": {"scale": "p1"}}
    w = W.mark(w, "step_seen", _NOW, today, step="scale", page="p1")                 # the same page load, drawn again
    assert "struggled" not in w
    w = W.mark(w, "step_seen", _NOW, today, step="scale", page="p2")                 # came back on a later page load
    assert w["struggled"] is True and w["seen"] == {"scale": "p1"}
    assert W.mark({}, "step_left", _NOW, today, step="rooms") == {"struggled": True}
    assert W.mark({}, "step_left", _NOW, today, step="calibration") == {} and W.mark({}, "step_seen", _NOW, today, step="plan", page="x") == {}


def test_the_record_keeps_the_named_keys_alone() -> None:
    assert W.clean_wizard({"seen": {"scale": "p" * 99, "Kitchen": "x"}, "struggled": "yes"}) == {"seen": {"scale": "p" * 64}}
    assert W.clean_wizard({"finished_day": "10 Nov", "started": {"at": "Kitchen"}}) == {"started": {"at": "intro"}}


def test_the_receivers_that_a_press_placed_are_kept_for_its_undo_and_an_empty_press_clears_them() -> None:
    """New. The command that puts each receiver into its room marks what it placed, as four values for each receiver.
    A value that is no number does not stay, and an undo marks nothing placed."""
    today = date.fromtimestamp(_NOW)
    w = W.mark({"offered": True}, "receivers_placed", _NOW, today, placed=_PLACED)
    assert w == {"offered": True, "receivers_placed": _PLACED}
    assert W.mark(w, "receivers_placed", _NOW, today, placed={}) == {"offered": True}
    bad = W.mark({}, "receivers_placed", _NOW, today, placed={"02:00:00:5A:5A:02": [1.0, "x", 2.4, "ground"], "02:00:00:5A:5A:03": [1.0, 2.0]})
    assert bad == {}


def test_the_steps_are_the_reports_one_list() -> None:
    """New. The record's steps and the usage report's words for them are one tuple, so a step that the report cannot
    name is never stored."""
    assert W.WIZARD_STEPS is report.AI_WIZARD_STEPS
    today = date.fromtimestamp(_NOW)
    assert W.mark({}, "step", _NOW, today, step="rooms_read", map_id="m1")["started"] == {"at": "rooms_read", "map_id": "m1"}
    assert W.mark({}, "step", _NOW, today, step="no such step")["started"] == {"at": "intro"}


async def test_the_write_goes_through_the_engines_settings_store_and_gives_the_stored_value(database, tmp_path) -> None:
    """New. async_mark reads the record from the engine's settings, marks it, and saves that key alone. A new set of
    store objects reads the record from the database."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    settings = SettingsStore(engine)
    await settings.async_load()
    engine.data[DOMAIN] = {DATA_SETTINGS: settings}
    assert await W.async_mark(engine, "receivers_placed", placed=_PLACED) == {"receivers_placed": _PLACED}
    assert settings.data["ai_map_wizard"] == {"receivers_placed": _PLACED}
    assert await W.async_mark(engine, "dismissed") == {"dismissed": True, "receivers_placed": _PLACED}
    again = SettingsStore(engine)
    await again.async_load()
    assert again.data["ai_map_wizard"] == {"dismissed": True, "receivers_placed": _PLACED}


async def test_with_no_settings_store_the_write_does_nothing() -> None:
    """New. Before the engine's start made the settings store, a mark gives an empty record and raises nothing."""
    engine = SimpleNamespace(data={})
    assert await W.async_mark(engine, "dismissed") == {}


@pytest.mark.parametrize("count, band", [(-1, "0"), (0, "0"), (1, "1"), (2, "2_3"), (3, "2_3"), (4, "4_6"), (6, "4_6"), (7, "7_12"),
                                         (12, "7_12"), (13, "gt12")])
def test_a_count_of_rooms_has_its_band(count, band) -> None:
    """New. Each edge of the bands that the usage report counts rooms and placed receivers in."""
    assert report.rooms_band(count) == band


@pytest.mark.parametrize("pct, band", [(0.0, "lt1"), (0.99, "lt1"), (1.0, "1_3"), (2.99, "1_3"), (3.0, "3_10"), (9.99, "3_10"), (10.0, "gt10")])
def test_a_scale_change_has_its_band(pct, band) -> None:
    """New. Each edge of the bands that the usage report counts a plan's scale change in."""
    assert report._scale_band(pct) == band  # noqa: SLF001


def test_the_open_edge_actions_are_the_four_that_the_report_counts() -> None:
    """New. The tool's four uses, in the order of the legacy list."""
    assert report.OPEN_EDGE_ACTIONS == ("tap", "all", "replaced", "removed")
    text = (Path(__file__).resolve().parents[2] / "custom_components/padspan_ha/telemetry.py").read_text(encoding="utf-8")
    assert "from .engine.padspan_engine.report import AI_WIZARD_STEPS, OPEN_EDGE_ACTIONS, rooms_band" in text
    assert "\nOPEN_EDGE_ACTIONS" not in text and "\ndef rooms_band" not in text and "\nAI_WIZARD_STEPS" not in text, \
        "the bridge's file holds no second definition"
