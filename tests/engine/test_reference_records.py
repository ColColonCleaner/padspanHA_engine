# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The reference records: the legacy harness runs from the worktree of the starting commit and writes the same records twice.

`tests/engine/reference/tools/write_records.py` runs the legacy tool
`tests/golden_poll.py`. Each case runs the tool as its own process, because the
harness needs the worktree's modules and the worktree's stand-ins for Home
Assistant, and this suite loads neither.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from tests.legacy_worktree import legacy, needs_legacy_worktree

TOOL = Path(__file__).resolve().parent / "reference" / "tools" / "write_records.py"
SCENARIO = "walk_phone"


def _run(out: Path, *more: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), "--out", str(out), *more], capture_output=True, text=True, timeout=600, check=False)


@needs_legacy_worktree
def test_a_scenario_gives_the_same_records_on_a_second_run_and_they_equal_the_legacy_suites_stored_output(tmp_path) -> None:
    first, second = _run(tmp_path / "a", "--scenario", SCENARIO), _run(tmp_path / "b", "--scenario", SCENARIO)
    assert first.returncode == 0 and second.returncode == 0, first.stderr + second.stderr
    records = (tmp_path / "a" / SCENARIO / "records.jsonl").read_bytes()
    assert records == (tmp_path / "b" / SCENARIO / "records.jsonl").read_bytes()
    info = json.loads((tmp_path / "a" / SCENARIO / "set.json").read_text(encoding="utf-8"))
    assert info["polls"] == len(records.splitlines()) > 100
    assert info["legacy_commit"].startswith(legacy.STARTING_COMMIT)
    assert info["equals_the_stored_output_of_the_legacy_suite"] in ("to every digit", "to 9 significant digits")
    record = json.loads(records.splitlines()[0])
    assert {"t", "poll_s", "objects", "events", "shared"} <= set(record)
    assert sorted(p.name for p in (tmp_path / "a").iterdir()) == [SCENARIO]


@needs_legacy_worktree
def test_a_scenario_that_the_harness_lacks_is_named_with_the_ones_that_it_has(tmp_path) -> None:
    run = _run(tmp_path, "--scenario", "no_such_walk")
    assert run.returncode == 2
    assert "no scenario no_such_walk" in run.stderr and "two_floors" in run.stderr
    assert not any(tmp_path.iterdir())
