# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's snapshot build gives the legacy build's record at each of the six builds of the snapshot harness.

The legacy harness `tests/golden_snapshot.py` made one fixed house and ran the
legacy snapshot build at six moments over twenty minutes
(reference/tools/write_sets.py, the set `snapshot_builds`). `reference/build_replay.py`
gives the engine's views that house through the contract's input messages,
feeds the same advertisements into the engine's ingest, and runs the engine's
build at the same moments. The two records of a build must hold the same text:
the whole snapshot, and what the build kept for the next one.

The other cases keep that comparison honest: it fails when a part of the house
changes, each for a part that reaches the build on another path, and the
replay loads no module of Home Assistant.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from padspan_engine.storage import compare
from tests.engine.reference import build_replay
from tests.legacy_worktree import needs_legacy_worktree

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "custom_components" / "padspan_ha" / "engine"
SET = "snapshot_builds"


def _expected(folder: Path) -> list[str]:
    return (folder / "records.jsonl").read_text(encoding="utf-8").splitlines()


def _first_difference(lines: list[str], expected: list[str]) -> int | None:
    return next((index for index, text in enumerate(lines) if text != expected[index]), None)


def _changed(reference_set, tmp_path: Path, change) -> tuple[Path, list[str]]:
    """A copy of the set with a changed house, and the legacy records."""
    folder, copy = reference_set(SET), tmp_path / "changed"
    shutil.copytree(folder, copy)
    house = json.loads((copy / "inputs.json").read_text(encoding="utf-8"))
    change(house)
    (copy / "inputs.json").write_text(json.dumps(house), encoding="utf-8", newline="\n")
    return copy, _expected(folder)


@needs_legacy_worktree
def test_the_engine_build_gives_the_legacy_record_at_each_build(reference_set, tmp_path) -> None:
    folder = reference_set(SET)
    expected = _expected(folder)
    records = build_replay.replay_builds(folder, tmp_path)
    lines = build_replay.lines(records)
    assert len(lines) == len(expected) == 6
    index = _first_difference(lines, expected)
    if index is not None:
        found = compare.differences(json.loads(expected[index]), json.loads(lines[index]))
        pytest.fail(f"build {index + 1} of 6: the engine's record differs from the legacy one\n" + "\n".join(found[:20]))
    # A second form of the same comparison: the whole text against the digest that the legacy tool wrote.
    info = json.loads((folder / "set.json").read_text(encoding="utf-8"))
    text = "".join(text + "\n" for text in lines)
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == info["records_sha256"]
    # The house takes the build through each kind of object, and the history keeps what a later build needs.
    kinds = {found["kind"] for found in records[0]["snapshot"]["objects"]["list"]}
    assert kinds == {"entity", "ble", "private_ble", "ibeacon"}
    assert [len(record["snapshot"]["objects"]["list"]) for record in records] == [26, 27, 27, 28, 28, 28]
    assert records[-1]["kept_for_the_next_build"]["object_history"] and records[-1]["kept_for_the_next_build"]["saved_files"]["history"]["saves"]


@needs_legacy_worktree
def test_the_comparison_fails_when_a_label_of_the_house_changes(reference_set, tmp_path) -> None:
    def change(house: dict) -> None:
        key = next(key for key, value in house["labels"].items() if value["label"] == "Bike")
        house["labels"][key]["label"] = "Another name"

    folder, expected = _changed(reference_set, tmp_path, change)
    assert _first_difference(build_replay.lines(build_replay.replay_builds(folder, tmp_path / "data", builds=1)), expected) == 0


@needs_legacy_worktree
def test_the_comparison_fails_when_a_state_of_home_assistant_changes(reference_set, tmp_path) -> None:
    """The states reach the build through the engine's view, which an input message of the contract fills."""
    def change(house: dict) -> None:
        state = next(state for state in house["states"] if state["entity_id"] == "sensor.phone_area")
        state["state"] = "Office"

    folder, expected = _changed(reference_set, tmp_path, change)
    assert _first_difference(build_replay.lines(build_replay.replay_builds(folder, tmp_path / "data", builds=1)), expected) == 0


@needs_legacy_worktree
def test_the_comparison_fails_when_the_bermuda_entry_is_gone(reference_set, tmp_path) -> None:
    """The build finds Bermuda's devices by the ids of the Bermuda config entries, which the engine's view keeps."""
    def change(house: dict) -> None:
        house["config_entries"] = [entry for entry in house["config_entries"] if entry["domain"] != "bermuda"]

    folder, expected = _changed(reference_set, tmp_path, change)
    assert _first_difference(build_replay.lines(build_replay.replay_builds(folder, tmp_path / "data", builds=1)), expected) == 0


@needs_legacy_worktree
def test_the_comparison_fails_when_a_receivers_device_is_gone(reference_set, tmp_path) -> None:
    """A receiver takes its area and its device from Home Assistant's device registry, through the receiver index."""
    def change(house: dict) -> None:
        house["devices"] = [device for device in house["devices"] if device["id"] != "d_kitchen"]

    folder, expected = _changed(reference_set, tmp_path, change)
    assert _first_difference(build_replay.lines(build_replay.replay_builds(folder, tmp_path / "data", builds=1)), expected) == 0


async def test_the_build_loads_the_built_in_name_tables_itself_on_the_engines_worker(monkeypatch, tmp_path) -> None:
    """This session loads the tables once for each test, so the replay above cannot see a build that never loads
    them. This case forgets the tables, and one build of an engine with no device reads them again."""
    import threading

    from padspan_engine import device_tables
    from padspan_engine.context import Engine
    from padspan_engine.storage import db

    readers = []
    load = device_tables.load_tables

    def _load() -> None:
        readers.append(threading.current_thread())
        load()

    monkeypatch.setattr(device_tables, "load_tables", _load)
    monkeypatch.setattr(device_tables, "_loaded", False)
    monkeypatch.setattr(device_tables, "_companies", {})
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    try:
        engine = Engine(database=connection, data_dir=tmp_path / "data")
        engine.bind_loop()
        assert device_tables.company(0x004C) is None
        await build_replay.SB._build_live_snapshot(engine)
        assert "Apple" in (device_tables.company(0x004C) or "")
        assert len(readers) == 1 and readers[0] is not threading.current_thread(), "the read ran on the engine's loop"
        # A later build costs no second read.
        await build_replay.SB._build_live_snapshot(engine)
        assert len(readers) == 1
    finally:
        connection.close()


async def test_the_load_of_the_name_tables_is_one_job_of_the_worker_and_costs_nothing_after_it(monkeypatch) -> None:
    from types import SimpleNamespace

    from padspan_engine import device_tables

    loads, jobs = [], []

    async def _job(function, *args):
        jobs.append(function)
        return function(*args)

    engine = SimpleNamespace(async_add_executor_job=_job)
    monkeypatch.setattr(device_tables, "load_tables", lambda: loads.append(1))
    monkeypatch.setattr(device_tables, "_loaded", False)
    await device_tables.async_load_tables(engine)
    assert loads == [1] and len(jobs) == 1
    # After the first time it costs nothing.
    monkeypatch.setattr(device_tables, "_loaded", True)
    await device_tables.async_load_tables(engine)
    assert loads == [1] and len(jobs) == 1


def test_the_replay_runs_the_engines_build_with_no_legacy_module_and_no_home_assistant() -> None:
    assert build_replay.SB.__name__ == "padspan_engine.snapshot_builder"
    assert Path(build_replay.SB.__file__).resolve().parent == ENGINE / "padspan_engine"
    code = ("import sys; sys.path[:0] = sys.argv[1:3]; from tests.engine.reference import build_replay; "
            "print(sorted(n for n in sys.modules if n.split('.')[0] in ('homeassistant', 'custom_components', 'voluptuous')))")
    run = subprocess.run([sys.executable, "-c", code, str(REPO), str(ENGINE)], capture_output=True, text=True, check=False)
    assert run.returncode == 0 and run.stdout.strip() == "[]", run.stdout + run.stderr
