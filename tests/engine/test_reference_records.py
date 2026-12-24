# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The reference sets: the legacy harness runs from the worktree of the starting commit and writes the same files twice.

`tests/engine/reference/tools/write_sets.py` runs the legacy tool
`tests/golden_poll.py`. Each case runs the tool as its own process, because the
harness needs the worktree's modules and the worktree's stand-ins for Home
Assistant, and this suite loads neither.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from padspan_engine.contract import messages
from tests.legacy_worktree import legacy, needs_legacy_worktree

TOOL = Path(__file__).resolve().parent / "reference" / "tools" / "write_sets.py"
SCENARIO = "walk_phone"
FILES = ["feed.jsonl", "inputs.json", "polls.jsonl", "records.jsonl", "script.jsonl", "set.json"]


def _run(out: Path, *more: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), "--out", str(out), *more], capture_output=True, text=True, timeout=600, check=False)


@pytest.fixture(scope="module")
def two_runs(tmp_path_factory) -> tuple[Path, Path]:
    """The scenario written twice, by two processes."""
    folders = tmp_path_factory.mktemp("reference-a"), tmp_path_factory.mktemp("reference-b")
    for folder in folders:
        run = _run(folder, "--scenario", SCENARIO)
        assert run.returncode == 0, run.stderr
    return folders[0] / SCENARIO, folders[1] / SCENARIO


@needs_legacy_worktree
def test_a_second_run_writes_the_same_bytes_into_each_file_of_the_set(two_runs) -> None:
    first, second = two_runs
    assert sorted(p.name for p in first.iterdir()) == FILES
    for name in FILES:
        assert (first / name).read_bytes() == (second / name).read_bytes(), name


@needs_legacy_worktree
def test_the_records_equal_the_output_that_the_legacy_suite_stores(two_runs) -> None:
    folder, _second = two_runs
    records = (folder / "records.jsonl").read_bytes()
    info = json.loads((folder / "set.json").read_text(encoding="utf-8"))
    assert info["polls"] == len(records.splitlines()) > 100
    assert info["legacy_commit"].startswith(legacy.STARTING_COMMIT)
    assert info["equals_the_stored_output_of_the_legacy_suite"] in ("to every digit", "to 9 significant digits")
    assert {"t", "poll_s", "objects", "events", "shared"} <= set(json.loads(records.splitlines()[0]))


@needs_legacy_worktree
def test_the_script_holds_a_line_for_each_poll_after_the_read_of_the_lists_that_the_poll_made(two_runs) -> None:
    folder, _second = two_runs
    polls = json.loads((folder / "set.json").read_text(encoding="utf-8"))["polls"]
    lines = [json.loads(line) for line in (folder / "script.jsonl").read_text(encoding="utf-8").splitlines()]
    assert lines[0] == {"script": 2, "scenario": SCENARIO}
    kinds = [next(iter(line)) for line in lines[1:]]
    assert set(kinds) == {"batch", "input", "tick"} and kinds.count("tick") == polls
    # The harness lists no scanner in Home Assistant's own list, so one input says so, before the first poll.
    assert kinds.count("input") == 1 and kinds.index("input") < kinds.index("tick")
    assert lines[1 + kinds.index("input")]["input"] == {"kind": "receivers", "data": {"receivers": [], "callbacks": False, "per_address": False}}
    for index, line in enumerate(lines):
        if "tick" in line:
            before = lines[index - 1]["batch"]
            assert len(before["lists_read"]) == 6 and before["now"] == line["tick"]["now"], f"line {index + 1}"
            assert set(line["tick"]) == {"now", "wall", "max_ads", "max_age_s", "cache_age_s", "cache_max_addrs"}
    paths = {record[0] for line in lines[1:] if "batch" in line for record in line["batch"]["records"]}
    assert messages.PATH_CALLBACK in paths and messages.PATH_LIST in paths and paths <= set(messages.PATHS)


@needs_legacy_worktree
def test_a_record_of_the_script_is_a_record_of_the_contracts_batch(two_runs) -> None:
    folder, _second = two_runs
    lines = [json.loads(line) for line in (folder / "script.jsonl").read_text(encoding="utf-8").splitlines()[1:]]
    batches = [messages.from_dict(messages.Batch, line["batch"]) for line in lines if "batch" in line]
    assert all(batch.now > 0 and batch.wall > 1_000_000_000 for batch in batches)
    for batch in batches:
        for record in batch.records:
            assert isinstance(record[1], str) and isinstance(record[2], str)
            if len(record) > 5 and record[5] is not None:
                assert set(record[5]) <= set(messages.ADVERT_KEYS), record[5]


@needs_legacy_worktree
def test_the_feed_and_the_polls_have_one_line_for_each_poll_and_the_inputs_hold_the_settings(two_runs) -> None:
    folder, _second = two_runs
    polls = json.loads((folder / "set.json").read_text(encoding="utf-8"))["polls"]
    feed = (folder / "feed.jsonl").read_text(encoding="utf-8").splitlines()
    given = (folder / "polls.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(feed) == len(given) == polls
    assert {"radios", "advertisements", "diag"} <= set(json.loads(feed[-1]))
    assert {"objects", "ble"} <= set(json.loads(given[-1]))
    inputs = json.loads((folder / "inputs.json").read_text(encoding="utf-8"))
    assert inputs["settings"]["presence_poll_interval_s"] == 5.0
    assert set(inputs) == {"settings", "model", "calibration", "adaptive", "resolver"}
    # The phone's walk has no house model, no learning store and a resolver that knows no phone.
    assert inputs["model"] is None and inputs["adaptive"] is None
    assert inputs["resolver"] == {"has_devices": False, "addresses": [], "answer": None}


@needs_legacy_worktree
def test_the_snapshot_harness_gives_a_set_with_its_six_builds_and_its_house(reference_set) -> None:
    folder = reference_set("snapshot_builds")
    assert sorted(p.name for p in folder.iterdir()) == ["feed.jsonl", "inputs.json", "records.jsonl", "script.jsonl", "set.json"]
    info = json.loads((folder / "set.json").read_text(encoding="utf-8"))
    records = (folder / "records.jsonl").read_text(encoding="utf-8").splitlines()
    assert info["builds"] == len(records) == info["feed_snapshots"] == 6
    assert info["equals_the_stored_output_of_the_legacy_suite"] == "to every digit"
    assert set(json.loads(records[0])) == {"at_s", "snapshot", "kept_for_the_next_build"}
    house = json.loads((folder / "inputs.json").read_text(encoding="utf-8"))
    assert set(house) == {"clock", "settings", "home", "areas", "devices", "entities", "states", "config_entries", "labels",
                          "device_registry", "calibration", "model", "object_history_file", "coordinator_data", "phone_keys"}
    assert set(house["clock"]) == {"monotonic_at_0", "wall_at_0"}
    # Home Assistant's side has the keys of the contract's input messages, and a pair of a device is a list.
    assert all(set(area) == set(messages.AREA_KEYS) for area in house["areas"])
    assert all(set(entity) == set(messages.ENTITY_KEYS) for entity in house["entities"])
    assert all(set(device) <= set(messages.DEVICE_KEYS) for device in house["devices"])
    assert any(device["connections"] and isinstance(device["connections"][0], list) for device in house["devices"])
    assert {entry["domain"] for entry in house["config_entries"]} == {"bermuda", "esphome"}
    # The resolver's one phone key is the sample key of the Bluetooth specification, as 16 bytes of hexadecimal text.
    assert [len(key["irk"]) for key in house["phone_keys"]] == [32]
    assert house["labels"] and house["device_registry"] and house["object_history_file"] and house["coordinator_data"]


def _capture_module():
    spec = importlib.util.spec_from_file_location("reference_capture", TOOL.with_name("capture.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_map_conversion_of_the_model_stand_in_is_recorded_as_one_factor_for_each_axis() -> None:
    capture = _capture_module()
    assert capture._factor(lambda x, y, map_id: (x / 10.0, y / 4.0), "divide") == {"divide": [10.0, 4.0]}
    assert capture._factor(lambda x, y, map_id: (x * 10.0, y * 2.5), "multiply") == {"multiply": [10.0, 2.5]}
    assert capture._factor(lambda x, y, map_id: None, "divide") is None


@pytest.mark.parametrize("function", [
    lambda x, y, map_id: (x * 0.1, y * 0.1),              # a product rounds in another way than a division
    lambda x, y, map_id: (x / 10.0 + 1.0, y / 10.0),      # an offset
    lambda x, y, map_id: None if x > 100 else (x / 10.0, y / 10.0),
])
def test_a_map_conversion_that_one_factor_cannot_hold_stops_the_tool(function) -> None:
    """A replay makes its stand-in from the recorded factor. A function that the factor does not give to each digit
    would make the replay differ from the harness with no sign of the cause."""
    capture = _capture_module()
    with pytest.raises(SystemExit):
        capture._factor(function, "divide")


@needs_legacy_worktree
def test_a_scenario_that_the_harness_lacks_is_named_with_the_ones_that_it_has(tmp_path) -> None:
    run = _run(tmp_path, "--scenario", "no_such_walk")
    assert run.returncode == 2
    assert "no scenario no_such_walk" in run.stderr and "two_floors" in run.stderr
    assert not any(tmp_path.iterdir())
