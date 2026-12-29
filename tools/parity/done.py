#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The progress of the conversion against the parity list (CONVERSION_PLAN.md, section 11).

    python tools/parity/done.py --check         check tools/parity/done.json, and print how many rows are closed
    python tools/parity/done.py --check FILE    the same for another progress file

tools/parity/done.json names each finished detail of a parity row:

    {"P0139": {"1": {"text": "<the detail's text>", "test": "tests/engine/test_points.py::test_a_point_keeps_its_place"},
               "4": {"text": "<the detail's text>", "note": "A reader's note: no behaviour to test"}}}

A detail's number is its place in the row's list, and the first detail is
number 1. A finished detail has a test that proves it, or a note. A note says
why no test applies, or which section or decision of the plan replaces a
legacy mechanism that the detail describes.

The check fails on a row or a number that the list does not hold, on a text
that is not that detail's text, on an entry with both a test and a note or
with neither, and on a test that does not exist. A row is closed when each of
its details is finished.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIST = Path(__file__).resolve().with_name("list")
DONE = Path(__file__).resolve().with_name("done.json")


def load_rows(folder: Path = LIST) -> dict[str, dict]:
    """Each row of the parity list by its ID."""
    rows: dict[str, dict] = {}
    for page in sorted(folder.glob("*.json")):
        for row in json.loads(page.read_text(encoding="utf-8")):
            rows[row["id"]] = row
    return rows


def proof_exists(reference: str, root: Path) -> bool:
    """True when the file of `path::name` exists and holds the name. A reference with no `::` names a whole file."""
    path, _, name = reference.partition("::")
    file = root / path
    if not file.is_file():
        return False
    return not name or name in file.read_text(encoding="utf-8", errors="replace")


def check(done: dict, rows: dict[str, dict], root: Path = ROOT) -> list[str]:
    """Each fault of the progress file."""
    faults: list[str] = []
    for row_id, details in sorted(done.items()):
        if row_id not in rows:
            faults.append(f"{row_id}: the parity list holds no such row")
            continue
        texts = rows[row_id]["details"]
        for number, entry in sorted(details.items(), key=lambda item: item[0].zfill(6)):
            where = f"{row_id} detail {number}"
            if not number.isdigit() or not 1 <= int(number) <= len(texts):
                faults.append(f"{where}: the row has {len(texts)} details, numbered from 1")
                continue
            if entry.get("text") != texts[int(number) - 1]:
                faults.append(f"{where}: the text is not the text of that detail in the list")
            has_test, has_note = bool(entry.get("test", "").strip()), bool(entry.get("note", "").strip())
            if has_test == has_note:
                faults.append(f"{where}: an entry has a test or a note, and never both")
            elif has_test and not proof_exists(entry["test"], root):
                faults.append(f"{where}: the test {entry['test']} does not exist")
    return faults


def closed_rows(done: dict, rows: dict[str, dict]) -> list[str]:
    """The ID of each row whose every detail is finished. A row with no detail is never closed by this file."""
    return sorted(row_id for row_id, details in done.items()
                  if row_id in rows and rows[row_id]["details"] and len(details) == len(rows[row_id]["details"]))


def main(argv: list[str], done_path: Path = DONE, list_folder: Path = LIST, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", type=Path, nargs="?", const=done_path, required=True, metavar="FILE")
    args = parser.parse_args(argv)
    rows = load_rows(list_folder)
    done = json.loads(args.check.read_text(encoding="utf-8"))
    faults = check(done, rows, root)
    for fault in faults:
        print(f"FAULT {fault}")
    finished = sum(len(details) for details in done.values())
    total = sum(len(row["details"]) for row in rows.values())
    closed = closed_rows(done, rows) if not faults else []
    print(f"{'FAIL' if faults else 'PASS'}: {len(faults)} faults, {finished} of {total} details finished, "
          f"{len(closed)} of {len(rows)} rows closed")
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
