# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The builders' settings in the engine package (house3d_builders.py), with the engine's own object.

The data file live_aboard_builders.json moved with the module, and the module reads it from its own folder. These
cases hold that the engine's file finds it, and that the first read runs on the engine's worker, as it ran in Home
Assistant's executor.
"""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

import pytest

from padspan_engine import house3d_builders as B
from padspan_engine.context import Engine


@pytest.fixture
def engine(tmp_path):
    connection = sqlite3.connect(":memory:")
    yield Engine(database=connection, data_dir=tmp_path)
    connection.close()


@pytest.fixture
def no_cache(monkeypatch):
    """Each case starts with no data read, and the module's cache is as it was after the case."""
    monkeypatch.setattr(B, "_cache", None)


def test_the_data_file_lies_beside_the_engines_module_and_holds_the_builders_lists(no_cache) -> None:
    assert B._FILE.parent.resolve() == Path(B.__file__).resolve().parent
    assert B._FILE.is_file() and B._FILE.parent.name == "padspan_engine"
    d = B.data()
    assert d["kinds"] and set(d["kinds"]) <= set(d["furniture"])
    assert B.BOX_KIND in d["furniture"], "what no builder fits is the builders' own box"
    assert d["figure"].get("params"), "the people figure's settings"
    # The clamps read the file: a known kind takes its own sizes, and an unknown kind the box's sizes.
    assert B.recipe_defaults(d["kinds"][0])["kind"] == d["kinds"][0]
    box = B.recipe_defaults("a_kind_from_a_newer_padspan")
    assert box["kind"] == "a_kind_from_a_newer_padspan"
    assert {k: box[k] for k in B.DIMS} == {k: d["furniture"][B.BOX_KIND]["size"][k][2] for k in B.DIMS}


async def test_the_first_read_runs_on_the_engines_worker_and_later_reads_take_the_cache(engine, no_cache, monkeypatch) -> None:
    threads: list[str] = []
    read = B._read

    def _counted_read():
        threads.append(threading.current_thread().name)
        return read()

    monkeypatch.setattr(B, "_read", _counted_read)
    first = await B.async_data(engine)
    assert first["kinds"] and len(threads) == 1
    assert threads[0] != threading.main_thread().name, "the file is read off the engine's loop"
    assert await B.async_data(engine) is first and B.data() is first and len(threads) == 1


async def test_a_missing_data_file_gives_empty_lists_and_the_clamps_fall_back_to_the_box(engine, no_cache, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(B, "_FILE", tmp_path / "no_such_file.json")
    d = await B.async_data(engine)
    assert d == {"kinds": [], "furniture": {}, "figure": {}}
    recipe = B.clamp_recipe({"kind": "sofa", "colors": ["#ABC"]})
    assert recipe["colors"] == ["#aabbcc"] and recipe["width_m"] == 0.6
    assert B.clamp_figure({"style": "lifelike"}) == {"colors": {}}
