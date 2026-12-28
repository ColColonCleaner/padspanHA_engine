"""The engine's form of the walk simulator is the legacy simulator.

The legacy harness tests/golden_poll.py runs two walks of tests/room_speed_sim.py
(run_sim_walk), and tests/engine/reference/tools/write_sets.py writes what the
legacy feed was fed in each walk as a script, and a record of each legacy poll.
tests/engine/room_speed_sim.py runs the same walk with the engine's feed and the
engine's solver. Its bridge must send the script line for line, and the engine's
record of each poll must hold the legacy record's text.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from padspan_engine import presence_coordinator
from padspan_engine.contract import messages
from tests.engine import room_speed_sim as sim
from tests.engine.reference.recorder import Recorder, line
from tests.legacy_worktree import needs_legacy_worktree

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "custom_components" / "padspan_ha" / "engine"
# The walks of golden_poll.SCENARIOS: the device, the seed and whether the house is drawn.
WALKS = {"walk_phone": (sim.PHONE, 0, False), "walk_tag_house_drawn": (sim.TAG, 1, True)}


def _walk_with_records(scenario: str) -> tuple[sim.Trace, list[str]]:
    """The engine simulator's walk of a scenario, and a record of each poll in the form of records.jsonl."""
    dev, seed, fabric = WALKS[scenario]
    recorders: dict[int, Recorder] = {}
    real = presence_coordinator.PresenceCoordinator._async_update_data

    async def _update(self):
        if id(self) not in recorders:
            recorders[id(self)] = Recorder(self, presence_coordinator.time)
        result = await real(self)
        recorders[id(self)].take(result)
        return result

    with patch.object(presence_coordinator.PresenceCoordinator, "_async_update_data", _update):
        trace = sim.run_walk(dev, seed, fabric=fabric, scenario=scenario)
    assert len(recorders) == 1
    return trace, [line(record) for record in next(iter(recorders.values())).polls]


def _first_difference(lines: list[str], expected: list[str]) -> int | None:
    return next((index for index, (text, want) in enumerate(zip(lines, expected)) if text != want), None)


def test_the_walks_are_the_walk_scenarios_of_the_legacy_harness() -> None:
    """The text of tests/golden_poll.py names each walk scenario, with its device, its seed and its house."""
    text = (REPO / "tests" / "golden_poll.py").read_text(encoding="utf-8")
    found = re.findall(r'"(\w+)": lambda: run_sim_walk\(sim\.(\w+), (\d+), fabric=(True|False)\)', text)
    assert {name: (getattr(sim, dev), int(seed), fabric == "True") for name, dev, seed, fabric in found} == WALKS


@needs_legacy_worktree
@pytest.mark.parametrize("scenario", sorted(WALKS))
def test_the_engine_walk_sends_the_legacy_script_and_gives_the_legacy_records(scenario, reference_set) -> None:
    folder = reference_set(scenario)
    trace, records = _walk_with_records(scenario)
    script = (folder / "script.jsonl").read_text(encoding="utf-8").splitlines()
    index = _first_difference(trace.script, script)
    assert index is None, f"{scenario}, script line {index + 1}:\n  engine {trace.script[index][:400]}\n  legacy {script[index][:400]}"
    assert len(trace.script) == len(script) > 1000
    expected = (folder / "records.jsonl").read_text(encoding="utf-8").splitlines()
    index = _first_difference(records, expected)
    assert index is None, f"{scenario}, poll {index + 1} of {len(expected)}: the engine's record differs from the legacy one"
    assert len(records) == len(expected) > 600


@pytest.mark.parametrize("fabric", [False, True])
def test_a_walk_counts_no_quiet_error(fabric) -> None:
    trace = sim.run_walk(sim.PHONE, 0, fabric=fabric, stays=[sim.Stay("Office", 8.0, 2.0, 130.0)])
    assert len(trace.shown) >= 25 and trace.shown[-1][1] == "Office"
    assert sim.quiet_error_sites() == {}


def _bridge():
    """A bridge with two scanners over an engine feed, at the simulator's clock."""
    from unittest.mock import MagicMock

    from padspan_engine import bluetooth_live
    from padspan_engine.const import DATA_SETTINGS, DOMAIN
    from padspan_engine.ingest import Ingest
    engine = MagicMock()
    engine.data = {DOMAIN: {DATA_SETTINGS: MagicMock(data=dict(sim.DEFAULT_SETTINGS))}}
    scanners = [sim.FakeScanner("02:00:00:5A:5A:01"), sim.FakeScanner("02:00:00:5A:5A:02")]
    clock = sim.Clock()
    return sim.Bridge(Ingest(bluetooth_live.BluetoothLive(engine)), clock, sim.FakeManager(scanners), "Den"), scanners, clock


def test_an_entry_that_leaves_a_list_is_a_record_of_the_lists_end_and_comes_back_with_its_content() -> None:
    bridge, (den, hall), clock = _bridge()
    with patch.object(sim._bl, "time", sim._bl.BridgeClock()):
        den.heard("02:00:00:5A:5A:10", -60, clock.monotonic(), 1)
        hall.heard("02:00:00:5A:5A:10", -70, clock.monotonic(), 1)
        bridge.read_lists()
        clock.t = 5.0
        del hall.discovered_devices_and_advertisement_data["02:00:00:5A:5A:10"]
        den.heard("02:00:00:5A:5A:10", -61, clock.monotonic(), 1)
        bridge.read_lists()
        after_end = _copy(bridge)
        clock.t = 10.0
        hall.heard("02:00:00:5A:5A:10", -72, clock.monotonic(), 1)
        bridge.read_lists()
        batches = [value for kind, value in (_kind(text) for text in bridge.script[1:]) if kind == "batch"]
        back = _copy(bridge)
    content = sim.list_content(*den.discovered_devices_and_advertisement_data["02:00:00:5A:5A:10"])
    assert [record[0] for record in batches[0]["records"]] == [messages.PATH_LIST, messages.PATH_LIST]
    # The changed strength goes without the content, and the entry that left goes as the list's end.
    assert batches[1]["records"] == [[messages.PATH_LIST, "02:00:00:5A:5A:10", "02:00:00:5A:5A:01", -61, 10005.0, None],
                                     [messages.PATH_LIST_END, "02:00:00:5A:5A:10", "02:00:00:5A:5A:02"]]
    assert batches[1]["lists_read"] == ["02:00:00:5A:5A:01", "02:00:00:5A:5A:02"]
    assert batches[2]["records"] == [[messages.PATH_LIST, "02:00:00:5A:5A:10", "02:00:00:5A:5A:02", -72, 10010.0, content]]
    # The engine's copy of the lists drops the entry at the list's end, and takes it back with its content.
    assert after_end == {"02:00:00:5A:5A:01": {"02:00:00:5A:5A:10": -61}, "02:00:00:5A:5A:02": {}}
    assert back == {"02:00:00:5A:5A:01": {"02:00:00:5A:5A:10": -61}, "02:00:00:5A:5A:02": {"02:00:00:5A:5A:10": -72}}


def _copy(bridge) -> dict[str, dict[str, int]]:
    """The engine's copy of each receiver's list: the strength of each entry, by source and address."""
    return {scanner.source: {address: advert.rssi for address, (_device, advert) in scanner.discovered_devices_and_advertisement_data.items()}
            for scanner in bridge.ingest.live.lists.async_current_scanners()}


def test_a_callbacks_content_goes_again_after_its_time() -> None:
    bridge, _scanners, clock = _bridge()
    content = sim.callback_content("", None, {0xFFFF: b"\x00\x00\x00\x01"}, {}, [], False)
    with patch.object(sim._bl, "time", sim._bl.BridgeClock()):
        for t in (0.0, 30.0, 59.9, 60.0, 61.0):
            clock.t = t
            bridge.callback("02:00:00:5A:5A:10", "02:00:00:5A:5A:01", -60, clock.monotonic(), content)
    sent = [_kind(text)[1]["records"][0][5] for text in bridge.script[1:]]
    assert sent == [content, None, None, content, None]


def _kind(text: str) -> tuple[str, dict]:
    import json
    value = json.loads(text)
    kind = next(iter(value))
    return kind, value[kind]


def test_the_simulator_loads_no_legacy_module_and_no_home_assistant() -> None:
    code = ("import sys; sys.path[:0] = sys.argv[1:3]; from tests.engine import room_speed_sim, floor_sim; "
            "print(sorted(n for n in sys.modules if n.split('.')[0] in ('homeassistant', 'custom_components')))")
    run = subprocess.run([sys.executable, "-c", code, str(REPO), str(ENGINE)], capture_output=True, text=True, check=False)
    assert run.returncode == 0 and run.stdout.strip() == "[]", run.stdout + run.stderr
