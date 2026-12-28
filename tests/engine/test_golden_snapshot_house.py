"""The engine form of the snapshot harness is the legacy harness's house.

tests/engine/reference/tools/write_sets.py runs the legacy harness tests/golden_snapshot.py from the worktree of the
starting commit, and it writes the reference set `snapshot_builds`: the house that the legacy build read
(inputs.json), what Home Assistant's side fed the legacy feed (script.jsonl), and the record of each build
(records.jsonl). tests/engine/golden_snapshot.py must give the engine the same house, its bridge must send the same
script, and the engine's build must give the same record at each build.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from padspan_engine import bluetooth_live as _bl
from tests.engine import golden_snapshot as gs
from tests.engine import room_speed_sim as sim
from tests.engine.reference import build_replay
from tests.legacy_worktree import needs_legacy_worktree

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "custom_components" / "padspan_ha" / "engine"


def _first_difference(value: Any, expected: Any, path: str = "") -> str | None:
    """The path of the first place where two JSON values differ, with both values there, or None."""
    if isinstance(value, dict) and isinstance(expected, dict):
        for key in [*expected, *(key for key in value if key not in expected)]:
            if key not in value or key not in expected:
                return f"{path}/{key}: engine {value.get(key, '(none)')!r}, legacy {expected.get(key, '(none)')!r}"
            found = _first_difference(value[key], expected[key], f"{path}/{key}")
            if found:
                return found
        return None
    if isinstance(value, list) and isinstance(expected, list):
        for index, (item, want) in enumerate(zip(value, expected)):
            found = _first_difference(item, want, f"{path}[{index}]")
            if found:
                return found
        if len(value) != len(expected):
            return f"{path}: engine {len(value)} items, legacy {len(expected)} items"
        return None
    if value != expected or type(value) is not type(expected):
        return f"{path}: engine {value!r}, legacy {expected!r}"
    return None


def _first_line(lines: list[str], expected: list[str]) -> int | None:
    return next((index for index, (text, want) in enumerate(zip(lines, expected)) if text != want), None)


def _bridge_settings() -> set[str]:
    """Each setting that tools/conversion/tables/settings.json gives the bridge."""
    table = json.loads((REPO / "tools" / "conversion" / "tables" / "settings.json").read_text(encoding="utf-8"))
    return {row["key"] for row in table["settings"] if row["owner"] == "bridge"}


@needs_legacy_worktree
def test_the_engine_house_is_the_house_of_the_reference_set_but_the_settings_of_the_bridge(reference_set) -> None:
    """The legacy house's settings are the legacy DEFAULT_SETTINGS with the harness's SETTINGS over them. The engine's
    DEFAULT_SETTINGS holds only the keys that tools/conversion/tables/settings.json gives the engine."""
    expected = json.loads((reference_set(gs.SNAPSHOT_SET) / "inputs.json").read_text(encoding="utf-8"))
    house = gs.inputs()
    bridge = _bridge_settings()
    # The engine house's settings lack exactly the legacy settings that the table gives the bridge.
    assert set(expected["settings"]) - set(house["settings"]) == set(expected["settings"]) & bridge
    expected["settings"] = {key: value for key, value in expected["settings"].items() if key not in bridge}
    assert house == expected, _first_difference(house, expected)


@needs_legacy_worktree
def test_the_engine_harness_sends_the_legacy_script_and_gives_the_legacy_records(reference_set) -> None:
    folder = reference_set(gs.SNAPSHOT_SET)
    script: list[str] = []
    records = build_replay.lines(gs.run(script))
    expected_script = (folder / "script.jsonl").read_text(encoding="utf-8").splitlines()
    index = _first_line(script, expected_script)
    assert index is None, f"script line {index + 1}:\n  engine {script[index][:400]}\n  legacy {expected_script[index][:400]}"
    assert len(script) == len(expected_script) > 200
    expected = (folder / "records.jsonl").read_text(encoding="utf-8").splitlines()
    index = _first_line(records, expected)
    assert index is None, (f"build {index + 1}: "
                           f"{_first_difference(json.loads(records[index]), json.loads(expected[index]))}")
    assert len(records) == len(expected) == len(gs.BUILD_AT)


def test_each_batch_of_the_bridge_sets_the_feeds_clock() -> None:
    """The feed reads the simulated clock under `_pinned`, so the count of the clock's sets holds the ingest's rule: it
    sets the feed's clock at each batch."""
    clock = sim.Clock()
    scanners = {gs.KITCHEN: gs.ESPHomeScanner(gs.KITCHEN, "Kitchen Proxy", "active")}
    engine, _stores = gs._house()
    try:
        with gs._pinned(clock, sim.FakeManager(list(scanners.values())), list(scanners.values()), [None], [None]) as pinned:
            live = _bl.BluetoothLive(engine)
            assert pinned.feed_clock.sets == 0
            for second in (1.0, 2.0, 3.0):
                gs._hear(gs._h(second, "02:00:00:5A:5A:01", {gs.KITCHEN: -50}, name="Lamp"), clock, scanners, live)
            assert pinned.feed_clock.sets == 3
            assert sum(1 for text in pinned.bridge(live).script if text.startswith('{"batch"')) == 3
    finally:
        engine.database.close()


def test_the_harness_loads_no_legacy_module_no_home_assistant_and_no_voluptuous() -> None:
    code = ("import sys; sys.path[:0] = sys.argv[1:3]; from tests.engine import golden_snapshot; "
            "print(sorted(n for n in sys.modules if n.split('.')[0] in ('homeassistant', 'custom_components', 'voluptuous')"
            " or (n.startswith('tests.') and not n.startswith('tests.engine'))))")
    run = subprocess.run([sys.executable, "-c", code, str(REPO), str(ENGINE)], capture_output=True, text=True, check=False)
    assert run.returncode == 0 and run.stdout.strip() == "[]", run.stdout + run.stderr
