# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's form of the poll harness's house is the legacy house.

The legacy harness tests/golden_poll.py runs its house twice (run_house): with a new install's settings, and with
OTHER_SETTINGS, a 10 s poll and adaptive learning. tests/engine/reference/tools/write_sets.py writes what the legacy
feed was fed in each run as a script, and a record of each legacy poll. tests/engine/golden_poll_house.py runs the same
house with the engine's feed and the engine's solver. Its bridge must send the script line for line, and the record of
each engine poll must hold the legacy record's text.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from tests.engine import golden_poll_house as gp
from tests.engine.reference.recorder import line
from tests.legacy_worktree import needs_legacy_worktree

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "custom_components" / "padspan_ha" / "engine"
# The house scenarios of golden_poll.SCENARIOS, with the arguments of run_house.
RUNS = {"two_floors": {}, "two_floors_other_settings": {"settings": gp.OTHER_SETTINGS, "poll_s": 10.0, "learning": True}}


def _first_difference(lines: list[str], expected: list[str]) -> int | None:
    return next((index for index, (text, want) in enumerate(zip(lines, expected)) if text != want), None)


@needs_legacy_worktree
@pytest.mark.parametrize("scenario", sorted(RUNS))
def test_the_engine_house_sends_the_legacy_script_and_gives_the_legacy_records(scenario, reference_set) -> None:
    folder = reference_set(scenario)
    rec = gp.run_house(scenario=scenario, **RUNS[scenario])
    script = (folder / "script.jsonl").read_text(encoding="utf-8").splitlines()
    index = _first_difference(rec.script, script)
    assert index is None, f"{scenario}, script line {index + 1}:\n  engine {rec.script[index][:400]}\n  legacy {script[index][:400]}"
    assert len(rec.script) == len(script) > 1000
    expected = (folder / "records.jsonl").read_text(encoding="utf-8").splitlines()
    records = [line(record) for record in rec.polls]
    index = _first_difference(records, expected)
    assert index is None, f"{scenario}, poll {index + 1} of {len(expected)}: the engine's record differs from the legacy one"
    assert len(records) == len(expected) > 100


def test_a_shorter_run_is_the_start_of_the_whole_run() -> None:
    """run_s ends the run early, and changes no poll before its end."""
    short, whole = gp.run_house(run_s=30.0), gp.run_house(run_s=60.0)
    assert len(short.polls) == 6 and len(whole.polls) == 12
    assert [line(record) for record in short.polls] == [line(record) for record in whole.polls[:6]]


@pytest.mark.parametrize("scenario", sorted(RUNS))
def test_the_house_counts_no_quiet_error(scenario) -> None:
    rec = gp.run_house(run_s=200.0, **RUNS[scenario])
    assert len(rec.polls) >= 20
    assert gp.sim.quiet_error_sites() == {}


def test_the_house_loads_no_legacy_module_no_home_assistant_and_no_voluptuous() -> None:
    code = ("import sys; sys.path[:0] = sys.argv[1:3]; from tests.engine import golden_poll_house; "
            "print(sorted(n for n in sys.modules if n.split('.')[0] in ('homeassistant', 'custom_components', 'voluptuous')"
            " or (n.startswith('tests.') and not n.startswith('tests.engine'))))")
    run = subprocess.run([sys.executable, "-c", code, str(REPO), str(ENGINE)], capture_output=True, text=True, check=False)
    assert run.returncode == 0 and run.stdout.strip() == "[]", run.stdout + run.stderr
