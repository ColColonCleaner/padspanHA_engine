# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Run the reference harness of the legacy build, and write a reference set for each scenario (CONVERSION_PLAN.md, section 13).

    python tests/engine/reference/tools/write_sets.py --out FOLDER
    python tests/engine/reference/tools/write_sets.py --out FOLDER --scenario walk_phone

The reference harness is the legacy test tool `tests/golden_poll.py`. It runs
the legacy Bluetooth feed and one real coordinator poll for each interval on a
simulated clock, and it takes a record after each poll: what the poll returned
for each device, the state that the coordinator keeps between polls, and the
events. Those records are the oracle for the engine.

This tool loads the harness from the worktree of the starting commit
(tools/conversion/legacy.py), runs each scenario, and writes for each one:

    <FOLDER>/<scenario>/records.jsonl   one record for each poll, with every digit: the oracle for the solver
    <FOLDER>/<scenario>/script.jsonl    the advertisement script: what the harness fed, as batches of the
                                        contract, with a line for each poll
    <FOLDER>/<scenario>/feed.jsonl      the legacy feed's snapshot at each poll: the oracle for the ingest
    <FOLDER>/<scenario>/polls.jsonl     the input of each poll: the device list and the feed's snapshot
    <FOLDER>/<scenario>/inputs.json     the settings of the scenario, and what the harness's stand-ins hold and do: the
                                        house model, the calibration, the learning store and the resolver
    <FOLDER>/<scenario>/set.json        the number of polls, the sha256 of each file, the legacy commit,
                                        and whether the records equal the output that the legacy suite
                                        stores for the scenario

capture.py, beside this file, records the four files in the middle with wrappers
on the legacy classes. The harness itself stays as it is.

A second legacy harness gives one more set, `snapshot_builds`. `tests/golden_snapshot.py`
runs the legacy snapshot build six times over twenty minutes on one fixed
house. Its set holds the six builds as `records.jsonl`, the advertisements as
`script.jsonl`, the legacy feed's snapshot at each build as `feed.jsonl`, and
the house as `inputs.json` (capture_house.py). It has no `polls.jsonl`, because
the build's own output is the oracle. The legacy suite stores one digest of
its output, to every digit.

The harness makes each value from seeded random numbers and a simulated clock,
so a second run on one machine writes the same bytes. The legacy suite stores
a digest of each scenario's output in `tests/golden/poll/digests.json`: to
every digit, and to 9 significant digits for a machine whose maths functions
round in another way. The tool exits 1 when a scenario's records equal
neither, because such records are no reference.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SNAPSHOT_SET = "snapshot_builds"


def legacy_root() -> Path:
    """The worktree of the starting commit."""
    spec = importlib.util.spec_from_file_location("conversion_legacy", ROOT / "tools" / "conversion" / "legacy.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.root()


def load_harness(worktree: Path):
    """The legacy modules `tests.golden_poll` and `tests.golden_tools`, loaded from the worktree with its own stand-ins for
    the `homeassistant` package. No module of this repository's `tests` or `custom_components` may be loaded first."""
    for name in list(sys.modules):
        if name == "tests" or name.startswith("tests.") or name == "custom_components" or name.startswith("custom_components."):
            raise SystemExit(f"{name} is loaded already, so the harness would not come from the worktree. Run this tool as its own process")
    sys.path.insert(0, str(worktree))
    importlib.import_module("tests.conftest")
    harness = importlib.import_module("tests.golden_poll")
    tools = importlib.import_module("tests.golden_tools")
    snapshot = importlib.import_module("tests.golden_snapshot")
    for module in (harness, tools, snapshot):
        if not Path(module.__file__).resolve().is_relative_to(worktree.resolve()):
            raise SystemExit(f"{module.__name__} did not load from the worktree: {module.__file__}")
    return harness, tools, snapshot


def write_snapshot_builds(snapshot, tools, capture, house, out: Path, commit: str) -> dict:
    """Runs the snapshot harness and writes its set. Returns what set.json holds."""
    capture.start(SNAPSHOT_SET)
    house.start()
    records = snapshot.run()
    exact = tools.lines(records)
    text = "".join(line + "\n" for line in exact)
    folder = out / SNAPSHOT_SET
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "records.jsonl").write_bytes(text.encode("utf-8"))
    files = capture.files()
    del files["polls.jsonl"]            # no solver runs in this harness
    files["inputs.json"] = tools.indented(house.house) + "\n" if house.house is not None else "null\n"
    hashes = {}
    for file_name, file_text in files.items():
        (folder / file_name).write_bytes(file_text.encode("utf-8"))
        hashes[file_name] = hashlib.sha256(file_text.encode("utf-8")).hexdigest()
    stored = tools.read_digests("snapshot").get("builds") or {}
    equal = "to every digit" if tools.digest(exact) == stored.get("sha256") else "no"
    info = {"scenario": SNAPSHOT_SET, "builds": len(records), "records_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "records_bytes": len(text.encode("utf-8")), "legacy_commit": commit, "math": tools.math_fingerprint(),
            "equals_the_stored_output_of_the_legacy_suite": equal, "sha256": hashes,
            "feed_snapshots": len(capture.feed), "script_lines": len(capture.script)}
    (folder / "set.json").write_bytes((json.dumps(info, indent=1) + "\n").encode("utf-8"))
    return info


def write_scenario(harness, tools, capture, name: str, out: Path, commit: str) -> dict:
    """Runs one scenario and writes its files. Returns what set.json holds."""
    capture.start(name)
    recorder = harness.SCENARIOS[name]()
    exact = tools.lines(recorder.polls)
    text = "".join(line + "\n" for line in exact)
    folder = out / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "records.jsonl").write_bytes(text.encode("utf-8"))
    hashes = {}
    for file_name, file_text in capture.files().items():
        (folder / file_name).write_bytes(file_text.encode("utf-8"))
        hashes[file_name] = hashlib.sha256(file_text.encode("utf-8")).hexdigest()
    # The legacy suite stores a digest of this scenario's output: to every digit, and to PORTABLE_DIGITS digits for a
    # machine whose maths functions round in another way.
    stored = tools.read_digests("poll").get(name) or {}
    if tools.digest(exact) == stored.get("sha256_exact"):
        equal = "to every digit"
    elif tools.digest(tools.lines(recorder.polls, tools.PORTABLE_DIGITS)) == stored.get("sha256"):
        equal = f"to {tools.PORTABLE_DIGITS} significant digits"
    else:
        equal = "no"
    info = {"scenario": name, "polls": len(recorder.polls), "records_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "records_bytes": len(text.encode("utf-8")), "legacy_commit": commit, "math": tools.math_fingerprint(),
            "equals_the_stored_output_of_the_legacy_suite": equal, "sha256": hashes,
            "feed_snapshots": len(capture.feed), "poll_inputs": len(capture.polls), "script_lines": len(capture.script)}
    (folder / "set.json").write_bytes((json.dumps(info, indent=1) + "\n").encode("utf-8"))
    return info


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True, type=Path, help="the folder for the reference sets")
    parser.add_argument("--scenario", action="append", help="one scenario of the harness. The default is each one")
    args = parser.parse_args(argv)
    worktree = legacy_root()
    commit = subprocess.run(["git", "-C", str(worktree), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    harness, tools, snapshot = load_harness(worktree)
    known = [*harness.SCENARIOS, SNAPSHOT_SET]
    names = args.scenario or known
    unknown = [name for name in names if name not in known]
    if unknown:
        print(f"the harness has no scenario {', '.join(unknown)}. It has: {', '.join(known)}", file=sys.stderr)
        return 2
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from capture import Capture
    from capture_house import HouseCapture

    capture = Capture(tools)
    house = HouseCapture(tools)
    differs = 0
    for name in names:
        if name == SNAPSHOT_SET:
            info = write_snapshot_builds(snapshot, tools, capture, house, args.out, commit)
            equal = info["equals_the_stored_output_of_the_legacy_suite"]
            differs += equal == "no"
            print(f"{name}: {info['builds']} builds, {info['records_bytes']} bytes, sha256 {info['records_sha256'][:16]}, "
                  f"equal to the legacy suite's stored output: {equal}. The script has {info['script_lines']} lines")
            continue
        info = write_scenario(harness, tools, capture, name, args.out, commit)
        equal = info["equals_the_stored_output_of_the_legacy_suite"]
        differs += equal == "no"
        print(f"{name}: {info['polls']} polls, {info['records_bytes']} bytes, sha256 {info['records_sha256'][:16]}, "
              f"equal to the legacy suite's stored output: {equal}. The script has {info['script_lines']} lines")
    if differs:
        print(f"{differs} scenarios differ from the stored output of the legacy suite, so they are no reference", file=sys.stderr)
    return 1 if differs else 0


if __name__ == "__main__":
    raise SystemExit(main())
