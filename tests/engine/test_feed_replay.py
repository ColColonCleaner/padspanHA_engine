# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's Bluetooth feed gives the legacy feed's snapshot at each poll of each reference scenario.

The legacy harness writes a scenario's script and the legacy feed's snapshot at
each poll (reference/tools/write_sets.py). `reference/replay.py` feeds the
script into the engine's ingest. The two snapshots of a poll must hold the same
text: each receiver, each advertisement, each age and each digit.
"""
from __future__ import annotations

import json

import pytest

from padspan_engine.storage import compare
from tests.engine.reference import replay
from tests.legacy_worktree import needs_legacy_worktree

SCENARIOS = ("walk_phone", "walk_tag_house_drawn", "two_floors", "two_floors_other_settings")


@needs_legacy_worktree
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_the_engine_feed_gives_the_legacy_snapshot_at_each_poll(scenario, reference_set, tmp_path) -> None:
    folder = reference_set(scenario)
    expected = (folder / "feed.jsonl").read_text(encoding="utf-8").splitlines()
    polls = 0
    for index, line in enumerate(replay.replay_feed(folder, tmp_path)):
        polls += 1
        if line != expected[index]:
            lines = compare.differences(json.loads(expected[index]), json.loads(line))
            pytest.fail(f"{scenario}, poll {index + 1} of {len(expected)}: the engine's snapshot differs from the legacy one\n"
                        + "\n".join(lines[:12]))
    assert polls == len(expected) > 100


@needs_legacy_worktree
def test_the_engine_feed_gives_the_legacy_snapshot_at_each_build_of_the_snapshot_set(reference_set, tmp_path) -> None:
    """The snapshot harness lists three receivers in Home Assistant's scanner list, which no poll scenario does. So
    its script holds an input of the kind `receivers` with them, and the feed's snapshot names each one."""
    folder = reference_set("snapshot_builds")
    expected = (folder / "feed.jsonl").read_text(encoding="utf-8").splitlines()
    lines = list(replay.replay_feed(folder, tmp_path))
    assert len(lines) == len(expected) == 6
    for index, line in enumerate(lines):
        if line != expected[index]:
            found = compare.differences(json.loads(expected[index]), json.loads(line))
            pytest.fail(f"build {index + 1} of 6: the engine's snapshot differs from the legacy one\n" + "\n".join(found[:12]))
    inputs = [value for kind, value in replay.read_script(folder / "script.jsonl") if kind == "input"]
    assert [len(value["data"]["receivers"]) for value in inputs] == [3]
    assert {radio["source"] for radio in json.loads(lines[0])["radios"]} >= {receiver["source"] for receiver in inputs[0]["data"]["receivers"]}


@needs_legacy_worktree
def test_the_replay_reaches_each_path_of_the_reseed_and_of_the_callback(reference_set, tmp_path) -> None:
    """A replay that never ran the reseed or the callback would prove nothing about them."""
    folder = reference_set("walk_phone")
    inputs = json.loads((folder / "inputs.json").read_text(encoding="utf-8"))
    engine, ingest = replay.make_feed(inputs["settings"], tmp_path)
    seeded = 0
    for kind, value in replay.read_script(folder / "script.jsonl"):
        if kind == "batch":
            ingest.apply(replay.messages.from_dict(replay.messages.Batch, value))
        elif kind == "input":
            ingest.receivers(value["data"])
        else:
            seeded += bool(ingest.tick(**value)["diag"].get("seeded"))
    engine.database.close()
    live = ingest.live
    assert seeded > 100 and live.seed_method == "per_scanner" and live.seed_scanner_count == 6 and live.seed_error == ""
    assert ingest.counts["records"] > 1000 and ingest.counts["unknown_paths"] == 0 and ingest.counts["content_missing"] == 0
    assert live.new_addresses >= 1 and any(live._rssi_samples.values())


def test_a_script_of_another_format_is_refused_with_both_numbers(tmp_path) -> None:
    script = tmp_path / "script.jsonl"
    script.write_text('{"script":1,"scenario":"old"}\n', encoding="utf-8")
    with pytest.raises(replay.ScriptError, match="format 1.*takes 2"):
        list(replay.read_script(script))
