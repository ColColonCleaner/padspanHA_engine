# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's solver gives the legacy solver's record at each poll of each reference scenario.

The legacy harness ran one real poll of the legacy class `PresenceCoordinator`
for each interval of a scenario, and it took a record after each: what the poll
returned for each device, the state that the class keeps between polls, and
the events (reference/tools/write_sets.py). `reference/solver_replay.py` gives
the engine's class the recorded input of each poll at the recorded clock
readings, and takes the same record. The two records of a poll must hold the
same text: each room, each position, each filter's state and each digit.

The other cases keep that comparison honest. It fails from the poll whose
input changed, it fails for another setting, the runs reach the paths that the
scenarios are there for, and the record leaves out no state of the class
without a reason.
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from padspan_engine import codec, poll_message
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.contract import messages
from padspan_engine.storage import compare
from tests.engine.reference import recorder, solver_replay
from tests.legacy_worktree import needs_legacy_worktree

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "custom_components" / "padspan_ha" / "engine"
SCENARIOS = ("walk_phone", "walk_tag_house_drawn", "two_floors", "two_floors_other_settings")
OUTSIDE = "__outside__"


@pytest.fixture(scope="module")
def runs(reference_set, tmp_path_factory):
    """A function that gives a scenario's set folder and the replay of each of its polls. A scenario runs once."""
    done: dict[str, tuple] = {}

    def _run(scenario: str) -> tuple:
        if scenario not in done:
            folder = reference_set(scenario)
            done[scenario] = (folder, solver_replay.replay_solver(folder, tmp_path_factory.mktemp(f"solver-{scenario}"),
                                                                  after_poll=_poll_message_check))
        return done[scenario]

    return _run


def _not_plain(value, path: str = "") -> tuple[str, str] | None:
    """The place and the type of the first value that JSON cannot hold, or that JSON gives back as another value: a
    NaN, an infinity, a tuple, which comes back as a list, a key that is no text, which comes back as text, and a
    type that JSON does not know. None when a reader gets each value as the solver held it."""
    if isinstance(value, float) and not math.isfinite(value):
        return path, f"float {value}"
    if value is None or isinstance(value, (str, int, float)):
        return None
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                return f"{path}/{key!r}", f"key of the type {type(key).__name__}"
            found = _not_plain(item, f"{path}/{key}")
            if found:
                return found
        return None
    if isinstance(value, list):
        return next((found for index, item in enumerate(value) if (found := _not_plain(item, f"{path}/{index}"))), None)
    return path, type(value).__name__


def _poll_message_check(number: int, solver, result: dict) -> dict:
    """The POLL message after one poll of a replay (poll_message.py), and whether it crosses the pipe whole.

    The replay runs the solver's poll itself, as the legacy harness did, so the base class sets no `data`. The check
    gives the solver the poll's result as `data` while the message is built, as the base class gives it after a good
    poll, and then gives back the value before, so the next poll and its record see the class as it was."""
    before = solver.data
    solver.data = result
    try:
        message = poll_message.build(solver, None, solver.engine.data[DOMAIN][DATA_SETTINGS].data, number)
    finally:
        solver.data = before
    plain = messages.to_dict(message)
    found = _not_plain(plain)
    try:
        encoded = codec.dumps(plain)
    except codec.CodecError as err:
        return {"number": number, "bytes": None, "same": False, "found": found, "error": str(err)}
    try:
        same = codec.loads(encoded) == json.loads(json.dumps(plain))
    except (TypeError, ValueError) as err:
        return {"number": number, "bytes": len(encoded), "same": False, "found": found, "error": str(err)}
    return {"number": number, "bytes": len(encoded), "same": same, "found": found, "error": None,
            "labelled": len(message.reasons), "objects": len(message.result or {})}


def _first_difference(lines: list[str], expected: list[str]) -> int | None:
    return next((index for index, text in enumerate(lines) if text != expected[index]), None)


@needs_legacy_worktree
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_the_engine_solver_gives_the_legacy_record_at_each_poll(scenario, runs) -> None:
    folder, run = runs(scenario)
    expected = (folder / "records.jsonl").read_text(encoding="utf-8").splitlines()
    lines = run.lines()
    assert len(lines) == len(expected) > 100
    index = _first_difference(lines, expected)
    if index is not None:
        found = compare.differences(json.loads(expected[index]), json.loads(lines[index]))
        pytest.fail(f"{scenario}, poll {index + 1} of {len(expected)}: the engine's record differs from the legacy one\n" + "\n".join(found[:12]))
    # A second form of the same comparison: the whole text against the digest that the legacy tool wrote.
    info = json.loads((folder / "set.json").read_text(encoding="utf-8"))
    text = "".join(text + "\n" for text in lines)
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == info["records_sha256"]


@needs_legacy_worktree
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_the_poll_message_of_each_poll_crosses_the_pipe_whole(scenario, runs) -> None:
    """The POLL message carries the solver's result whole, with no filter (poll_message.py). Each value of a real
    result must reach the bridge as the solver held it: the codec's round trip equals a plain JSON round trip."""
    run = runs(scenario)[1]
    checks = run.after_poll
    assert len(checks) == len(run.records) > 100
    assert [check["number"] for check in checks] == list(range(1, len(checks) + 1))
    bad = [check for check in checks if not check["same"]]
    assert not bad, f"{scenario}: {len(bad)} messages do not cross the pipe whole: " + "; ".join(
        f"poll {check['number']}: {check['found']} {check['error'] or ''}" for check in bad[:10])
    # The round trip above changes a tuple and a key that is no text in the same way on both sides. So the walk of
    # each value holds that the message has none.
    changed = [check for check in checks if check["found"]]
    assert not changed, f"{scenario}: a reader gets another value than the solver held: " + "; ".join(
        f"poll {check['number']}: {check['found']}" for check in changed[:10])
    # The houses of two floors hold devices with a label, so their reasons hold some too. A walk's one device has no
    # label.
    assert any(check["labelled"] for check in checks) == scenario.startswith("two_floors")
    assert all(check["objects"] for check in checks[1:])


def test_the_replay_runs_the_engines_class_with_no_legacy_module_and_no_home_assistant() -> None:
    """A fresh interpreter loads the replay, and then holds no module of Home Assistant and none of the legacy
    integration. Another test of the session could load one, so this session's own modules prove nothing."""
    assert solver_replay.presence_coordinator.__name__ == "padspan_engine.presence_coordinator"
    assert Path(solver_replay.presence_coordinator.__file__).resolve().parent == ENGINE / "padspan_engine"
    code = ("import sys; sys.path[:0] = sys.argv[1:3]; from tests.engine.reference import solver_replay; "
            "print(sorted(n for n in sys.modules if n.split('.')[0] in ('homeassistant', 'custom_components')))")
    run = subprocess.run([sys.executable, "-c", code, str(REPO), str(ENGINE)], capture_output=True, text=True, check=False)
    assert run.returncode == 0 and run.stdout.strip() == "[]", run.stdout + run.stderr


@needs_legacy_worktree
def test_the_comparison_fails_from_the_poll_whose_input_changed(reference_set, tmp_path) -> None:
    """Each strength of poll 21 is 7 dB lower. The 20 polls before it still equal the legacy records."""
    folder, changed = reference_set("walk_phone"), tmp_path / "changed"
    shutil.copytree(folder, changed)
    polls = (changed / "polls.jsonl").read_text(encoding="utf-8").splitlines()
    poll = json.loads(polls[20])
    strengths = [advertisement for advertisement in poll["ble"]["advertisements"] if isinstance(advertisement.get("rssi"), int)]
    assert strengths
    for advertisement in strengths:
        advertisement["rssi"] -= 7
    polls[20] = json.dumps(poll, separators=(",", ":"))
    (changed / "polls.jsonl").write_text("".join(text + "\n" for text in polls), encoding="utf-8", newline="\n")
    expected = (folder / "records.jsonl").read_text(encoding="utf-8").splitlines()
    assert _first_difference(solver_replay.replay_solver(changed, tmp_path / "data", polls=30).lines(), expected) == 20


@needs_legacy_worktree
def test_the_comparison_fails_for_another_setting(reference_set, tmp_path) -> None:
    folder, changed = reference_set("walk_phone"), tmp_path / "changed"
    shutil.copytree(folder, changed)
    inputs = json.loads((changed / "inputs.json").read_text(encoding="utf-8"))
    inputs["settings"]["kalman_q"] *= 2
    (changed / "inputs.json").write_text(json.dumps(inputs), encoding="utf-8", newline="\n")
    expected = (folder / "records.jsonl").read_text(encoding="utf-8").splitlines()
    at = _first_difference(solver_replay.replay_solver(changed, tmp_path / "data", polls=10).lines(), expected)
    assert at is not None and at < 5


@needs_legacy_worktree
def test_each_attribute_of_the_class_is_recorded_or_left_out_with_a_reason(runs) -> None:
    """State that the class gains later is recorded, or left out on purpose: its name goes into one list of
    reference/recorder.py."""
    lists = [set(recorder.STATE_BY_KEY), set(recorder.STATE_BY_ADDR), set(recorder.STATE_SHARED), set(recorder.STATE_LEFT_OUT)]
    named = set().union(*lists)
    assert sum(len(names) for names in lists) == len(named), "a name is in two of the lists"
    seen: set[str] = set()
    for scenario in SCENARIOS:
        attributes = runs(scenario)[1].attributes
        unknown = attributes - named - set(recorder.WRAPPED)
        assert not unknown, f"{scenario}: the class has state that the record does not know: {sorted(unknown)}"
        seen |= attributes
    assert named - set(recorder.STATE_LEFT_OUT) <= seen, sorted(named - set(recorder.STATE_LEFT_OUT) - seen)


@needs_legacy_worktree
def test_the_runs_reach_the_paths_that_the_scenarios_are_there_for(runs) -> None:
    """Equal records prove little for a path that no poll took."""
    house, other = runs("two_floors")[1].records, runs("two_floors_other_settings")[1].records
    results = [value["result"] or {} for record in house for value in record["objects"].values()]
    assert {result.get("floor_id") for result in results} >= {"main", "upper", OUTSIDE}
    assert len({result.get("room") for result in results if result.get("room")}) >= 9
    assert sum(len(record["events"].get("room_changes") or []) for record in house) >= 20
    assert any(record["events"].get("arrived") for record in house) and any(record["events"].get("departed") for record in house)
    # The poll itself saves calibration points from the pinned beacons, with an id from the counter.
    saved = [point for record in house for point in record["saved_points"]]
    assert len(saved) >= 6 and saved[0]["id"].startswith("cp_") and house[-1]["calibration_points"] == 48 + len(saved)
    # The learning store learns in the scenario with the other settings, and the last record holds all of it.
    assert len({record["learned"] for record in other}) > 10 and other[-1]["learned_in_all"]["stats"]["total_observations"] > 0
    # Each walk takes its one device through each room of the ground floor.
    for scenario in ("walk_phone", "walk_tag_house_drawn"):
        walk = runs(scenario)[1].records
        assert len({value["result"].get("room") for record in walk for value in record["objects"].values() if value["result"]}) >= 6
        assert sum(len(record["events"].get("room_changes") or []) for record in walk) >= 20


@needs_legacy_worktree
def test_what_the_solver_hands_to_the_bridge_agrees_with_the_records(runs) -> None:
    """The legacy harness kept no event of Home Assistant's bus. The engine's class puts each one into the engine's
    outbox, so the replay can hold it against the arrivals and the departures of the records."""
    fired = 0
    for scenario in SCENARIOS:
        run = runs(scenario)[1]
        assert run.refused_events == {} and run.requests == []
        events = {(number, event.type, event.data["device_key"]) for number, event in run.bus_events}
        expected = set()
        for number, record in enumerate(run.records, start=1):
            # The legacy rule fires an event for a device with a label alone.
            for name, event_type in (("arrived", "padspan_device_arrived"), ("departed", "padspan_device_departed")):
                for key in record["events"].get(name) or []:
                    if ((record["objects"].get(key) or {}).get("result") or {}).get("user_label"):
                        expected.add((number, event_type, key))
        assert events == expected, scenario
        fired += len(events)
        # The class sets what the bridge's features take at each poll, and its present keys are the next poll's
        # earlier keys.
        assert len(run.poll_ends) == len(run.records)
        for end, record in zip(run.poll_ends, run.records):
            assert sorted(end) == ["candidates", "present", "receiver_rooms"]
            assert end["present"] == sorted(record["shared"]["_prev_present"]["__set__"])
    assert fired >= 2
