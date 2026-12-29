# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/parity/done.py checks the progress file of the conversion against the parity list.

Each case builds a small list in a temporary folder. tools/conversion/checks.json
runs the check of the committed progress file.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "parity" / "done.py"
ROWS = {"P0001": {"id": "P0001", "details": ["a point keeps its place", "the list sorts by name", "a reader's remark"]},
        "P0002": {"id": "P0002", "details": ["one detail"]},
        "P0003": {"id": "P0003", "details": []}}


def _load():
    spec = importlib.util.spec_from_file_location("parity_done", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


done = _load()


@pytest.fixture
def root(tmp_path) -> Path:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_points.py").write_text("def test_a_point_keeps_its_place():\n    pass\n", encoding="utf-8")
    return tmp_path


def _entry(text: str, **rest) -> dict:
    return {"text": text, **rest}


def test_a_detail_with_its_text_and_a_test_that_exists_has_no_fault(root) -> None:
    progress = {"P0001": {"1": _entry("a point keeps its place", test="tests/test_points.py::test_a_point_keeps_its_place")}}
    assert done.check(progress, ROWS, root) == []


def test_a_detail_with_a_note_and_no_test_has_no_fault(root) -> None:
    progress = {"P0001": {"3": _entry("a reader's remark", note="A reader's note: no behaviour to test")}}
    assert done.check(progress, ROWS, root) == []


def test_a_row_that_the_list_does_not_hold_is_a_fault(root) -> None:
    assert done.check({"P0999": {}}, ROWS, root) == ["P0999: the parity list holds no such row"]


def test_a_number_outside_the_rows_details_is_a_fault_and_the_first_detail_is_number_1(root) -> None:
    for number in ("0", "4", "x"):
        faults = done.check({"P0001": {number: _entry("a point keeps its place", note="n")}}, ROWS, root)
        assert faults == [f"P0001 detail {number}: the row has 3 details, numbered from 1"]


def test_a_text_that_is_not_the_details_text_is_a_fault(root) -> None:
    faults = done.check({"P0001": {"2": _entry("a point keeps its place", note="n")}}, ROWS, root)
    assert faults == ["P0001 detail 2: the text is not the text of that detail in the list"]


def test_an_entry_with_a_test_and_a_note_or_with_neither_is_a_fault(root) -> None:
    both = _entry("one detail", test="tests/test_points.py", note="n")
    neither = _entry("one detail")
    for entry in (both, neither):
        assert done.check({"P0002": {"1": entry}}, ROWS, root) == ["P0002 detail 1: an entry has a test or a note, and never both"]


def test_a_test_whose_file_or_name_does_not_exist_is_a_fault(root) -> None:
    for reference in ("tests/test_gone.py::test_x", "tests/test_points.py::test_no_such_name"):
        faults = done.check({"P0002": {"1": _entry("one detail", test=reference)}}, ROWS, root)
        assert faults == [f"P0002 detail 1: the test {reference} does not exist"]


def test_a_reference_with_no_name_names_the_whole_file(root) -> None:
    assert done.check({"P0002": {"1": _entry("one detail", test="tests/test_points.py")}}, ROWS, root) == []


def test_a_row_is_closed_when_each_detail_is_finished_and_a_row_with_no_detail_is_not(root) -> None:
    progress = {"P0001": {"1": _entry("a point keeps its place", note="n")},
                "P0002": {"1": _entry("one detail", note="n")}, "P0003": {}}
    assert done.closed_rows(progress, ROWS) == ["P0002"]


def test_the_command_fails_on_a_fault_and_passes_on_a_clean_file(root, capsys) -> None:
    folder = root / "list"
    folder.mkdir()
    (folder / "area.json").write_text(json.dumps(list(ROWS.values())), encoding="utf-8")
    progress = root / "done.json"
    progress.write_text(json.dumps({"P0002": {"1": _entry("one detail", note="n")}}), encoding="utf-8")
    assert done.main(["--check"], done_path=progress, list_folder=folder, root=root) == 0
    assert "PASS: 0 faults, 1 of 4 details finished, 1 of 3 rows closed" in capsys.readouterr().out
    progress.write_text(json.dumps({"P0002": {"2": _entry("one detail", note="n")}}), encoding="utf-8")
    assert done.main(["--check"], done_path=progress, list_folder=folder, root=root) == 1
    assert "FAULT P0002 detail 2" in capsys.readouterr().out
    # A file that the command names is the one that it checks.
    other = root / "other.json"
    other.write_text("{}", encoding="utf-8")
    assert done.main(["--check", str(other)], done_path=progress, list_folder=folder, root=root) == 0
