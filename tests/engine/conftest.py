# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's tests import `padspan_engine` as a top-level package, as the engine's own process does."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

ENGINE_DIR = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))


@pytest.fixture(autouse=True)
def _fresh_quiet_error_counts():
    """The counts of the quietly handled errors (quiet_errors.py) live for the whole process. Each test starts from none."""
    from padspan_engine import quiet_errors
    quiet_errors.reset()
    yield


# The day at which the licence's moments are read (licence._clock): before December 1, when the free basics start
# and two add-ons go on sale. The legacy suite fixed the same day for each test, so a moved test keeps its day. A test
# of the moment sets the clock itself.
LICENCE_TODAY_TS = 1796040000.0  # 2026-11-30T12:00:00Z


@pytest.fixture(autouse=True)
def _licence_clock_before_dec1(monkeypatch):
    from padspan_engine import licence
    monkeypatch.setattr(licence, "_clock", lambda: LICENCE_TODAY_TS)


REPO = Path(__file__).resolve().parents[2]
UPGRADE_FIXTURE = REPO / "tests_ha" / "upgrade_fixtures" / "v0.38.231.json"
STORE_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "stores"


@pytest.fixture
def synthetic_config(tmp_path) -> Path:
    """A made-up Home Assistant config folder: each store of the upgrade fixture, each synthetic store file, one
    Traceback segment and one capture session, under `.storage`."""
    config = tmp_path / "config"
    storage = config / ".storage"
    storage.mkdir(parents=True)
    for name, store in json.loads(UPGRADE_FIXTURE.read_text(encoding="utf-8"))["storage"].items():
        (storage / name).write_text(json.dumps(store), encoding="utf-8")
    for path in STORE_FIXTURES.iterdir():
        shutil.copyfile(path, storage / path.name)
    segments = storage / "padspan_ha.traceback_segments"
    segments.mkdir()
    frames = [{"ts": 100.0 + 30 * n, "o": [{"k": "02:00:00:5A:5A:01", "r": "Hall", "x_m": 1.5, "y_m": 2.0, "f": "ground"}]} for n in range(3)]
    (segments / "20260101.jsonl").write_text("".join(json.dumps(f) + "\n" for f in frames), encoding="utf-8")
    captures = storage / "padspan_ha.capture_sessions"
    captures.mkdir()
    (captures / "session-a.jsonl").write_bytes(b'{"t":1}\n')
    return config


@pytest.fixture(scope="session")
def reference_set(tmp_path_factory):
    """A function that gives the folder of one scenario's reference set. The legacy harness writes each set once in a
    session, as its own process, from the worktree of the starting commit (reference/tools/write_sets.py)."""
    import subprocess

    tool = Path(__file__).resolve().parent / "reference" / "tools" / "write_sets.py"
    out = tmp_path_factory.mktemp("reference-sets")
    written: dict[str, Path] = {}

    def _folder(scenario: str) -> Path:
        if scenario not in written:
            run = subprocess.run([sys.executable, str(tool), "--out", str(out), "--scenario", scenario], capture_output=True,
                                 text=True, timeout=900, check=False)
            assert run.returncode == 0, run.stderr
            written[scenario] = out / scenario
        return written[scenario]

    return _folder


@pytest.fixture(scope="session", autouse=True)
def _name_tables():
    """The built-in name tables (device_tables.py), read once for the session, so any test can read a maker."""
    from padspan_engine import device_tables
    device_tables.load_tables()
