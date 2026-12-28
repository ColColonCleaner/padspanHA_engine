# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The check that gives each legacy test a fate and runs none (tools/conversion/legacy_tests.py).

Each case builds a small worktree and a small tree in a temporary folder, and
runs the check's functions on them.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools" / "conversion"
sys.path.insert(0, str(TOOLS))

import legacy_tests  # noqa: E402

TABLE = TOOLS / "tables" / "legacy-tests.json"
LEGACY_A = "def test_one():\n    pass\n\n\nasync def test_two():\n    pass\n\n\ndef helper():\n    pass\n"
LEGACY_B = "class TestRoom:\n    def test_enter(self):\n        pass\n\n    def other(self):\n        pass\n\n\nclass Helper:\n    def test_no(self):\n        pass\n"
NEW = "def test_the_room_takes_a_person():\n    pass\n"
RUFF = "[tool.ruff.lint]\nselect = [\"TID251\"]\nextend-select = [\"I\"]\n"


def write(folder: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return folder


@pytest.fixture
def worktree(tmp_path: Path) -> Path:
    return write(tmp_path / "starting", {"tests/test_a.py": LEGACY_A, "tests_ha/test_b.py": LEGACY_B, "tests/helper.py": LEGACY_A})


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    return write(tmp_path / "tree", {"tests/engine/test_room.py": NEW, "pyproject.toml": RUFF})


def faults(worktree: Path, tree: Path, table: dict) -> list[str]:
    return legacy_tests.judge(legacy_tests.legacy_tests(worktree), table, tree)["faults"]


def test_the_list_holds_each_test_function_and_each_method_of_a_test_class_from_both_test_folders(worktree: Path) -> None:
    assert legacy_tests.legacy_tests(worktree) == {
        "tests/test_a.py": ["test_one", "test_two"],
        "tests_ha/test_b.py": ["TestRoom::test_enter"],
    }


def test_a_file_that_does_not_parse_gives_no_test_and_does_not_end_the_run(worktree: Path) -> None:
    write(worktree, {"tests/test_broken.py": "def test_x(:\n"})
    assert legacy_tests.legacy_tests(worktree)["tests/test_broken.py"] == []


def test_a_legacy_test_with_no_row_has_no_fate_and_is_no_fault(worktree: Path, tree: Path) -> None:
    result = legacy_tests.judge(legacy_tests.legacy_tests(worktree), {}, tree)
    assert result["faults"] == []
    assert set(result["fates"].values()) == {legacy_tests.NO_FATE}
    assert len(result["fates"]) == 3


def test_the_longest_key_gives_a_test_its_fate(worktree: Path, tree: Path) -> None:
    table = {
        "tests/test_a.py": {"fate": "gone", "why": "the view goes"},
        "tests/test_a.py::test_two": {"fate": "test", "test": "tests/engine/test_room.py::test_the_room_takes_a_person"},
        "tests_ha/test_b.py::TestRoom": {"fate": "lint", "rule": "TID251"},
    }
    result = legacy_tests.judge(legacy_tests.legacy_tests(worktree), table, tree)
    assert result["faults"] == []
    assert result["fates"] == {
        "tests/test_a.py::test_one": "gone",
        "tests/test_a.py::test_two": "test",
        "tests_ha/test_b.py::TestRoom::test_enter": "lint",
    }


@pytest.mark.parametrize(("key", "row", "words"), [
    ("tests/test_gone.py", {"fate": "gone", "why": "x"}, "covers no legacy test"),
    ("tests/test_a.py::test_three", {"fate": "gone", "why": "x"}, "covers no legacy test"),
    ("tests/helper.py", {"fate": "gone", "why": "x"}, "covers no legacy test"),
    ("tests/test_a.py::test_one", {"fate": "moved"}, "no fate of"),
    ("tests/test_a.py::test_one", "gone", "no fate of"),
    ("tests/test_a.py::test_one", {"fate": "gone", "why": " "}, "with no `why`"),
    ("tests/test_a.py::test_one", {"fate": "lint"}, "with no `rule`"),
    ("tests/test_a.py::test_one", {"fate": "lint", "rule": "BLE001"}, "does not select the rule BLE001"),
    ("tests/test_a.py::test_one", {"fate": "test"}, "with no `test`"),
    ("tests/test_a.py::test_one", {"fate": "test", "test": "tests/engine/test_room.py::test_absent"}, "holds no such test"),
    ("tests/test_a.py::test_one", {"fate": "test", "test": "tests/engine/test_absent.py::test_x"}, "holds no such test"),
    ("tests/test_a.py::test_one", {"fate": "test", "test": "tests/engine/test_room.py"}, "holds no such test"),
    ("tests/test_a.py::test_one", {"fate": "test", "test": ["tests/engine/test_room.py::test_the_room_takes_a_person", "tests/test_a.py::test_two"]},
     "is a legacy test"),
])
def test_a_row_with_a_fault_fails_the_check(worktree: Path, tree: Path, key: str, row: object, words: str) -> None:
    found = faults(worktree, tree, {key: row})
    assert len(found) == 1, found
    assert words in found[0] and key in found[0]


def test_a_linter_rule_counts_when_the_configuration_selects_it_or_its_prefix(worktree: Path, tree: Path) -> None:
    for rule in ("TID251", "I001"):
        assert faults(worktree, tree, {"tests/test_a.py::test_one": {"fate": "lint", "rule": rule}}) == []
    (tree / "pyproject.toml").unlink()
    assert len(faults(worktree, tree, {"tests/test_a.py::test_one": {"fate": "lint", "rule": "TID251"}})) == 1


def test_a_legacy_test_file_with_a_fate_for_each_test_must_leave_the_tree(worktree: Path, tree: Path) -> None:
    write(tree, {"tests/test_a.py": LEGACY_A})
    one = {"tests/test_a.py::test_one": {"fate": "gone", "why": "the view goes"}}
    assert faults(worktree, tree, one) == []
    whole = {"tests/test_a.py": {"fate": "gone", "why": "the view goes"}}
    assert faults(worktree, tree, whole) == ["each test of the legacy test file has a fate, and the file is still in the tree: tests/test_a.py"]
    (tree / "tests/test_a.py").unlink()
    assert faults(worktree, tree, whole) == []


def test_the_run_counts_each_fate_writes_the_report_and_fails_at_the_gate_while_a_test_has_no_fate(worktree: Path, tree: Path, tmp_path: Path, capsys) -> None:
    table = tmp_path / "table.json"
    table.write_text(json.dumps({"tests": {"tests/test_a.py::test_one": {"fate": "gone", "why": "the view goes"}}}), encoding="utf-8")
    report = tmp_path / "report.tsv"
    assert legacy_tests.main(["--check", str(table), "--report", str(report)], root=tree, worktree=worktree) == 0
    out = capsys.readouterr().out
    assert "PASS: 3 legacy tests in 2 files of the starting commit, and none ran." in out
    assert "A new test: 0, a linter rule: 0, gone: 1, no fate yet: 2" in out
    assert report.read_text(encoding="utf-8").splitlines() == [
        "gone\ttests/test_a.py::test_one", "none\ttests/test_a.py::test_two", "none\ttests_ha/test_b.py::TestRoom::test_enter"]
    assert legacy_tests.main(["--check", str(table), "--complete"], root=tree, worktree=worktree) == 1
    out = capsys.readouterr().out
    assert "FAULT: 2 legacy tests have no fate" in out and "FAIL:" in out


def test_the_check_imports_and_runs_no_legacy_test(worktree: Path, tree: Path, tmp_path: Path) -> None:
    mark = tmp_path / "ran.txt"
    write(worktree, {"tests/test_side_effect.py": f"from pathlib import Path\nPath({str(mark)!r}).write_text('x')\n\n\ndef test_x():\n    Path({str(mark)!r}).write_text('x')\n"})
    table = tmp_path / "table.json"
    table.write_text('{"tests": {}}', encoding="utf-8")
    assert legacy_tests.main(["--check", str(table)], root=tree, worktree=worktree) == 0
    assert not mark.exists()


def test_the_table_of_the_repository_passes_against_the_worktree_of_the_starting_commit(capsys) -> None:
    found = legacy_tests.legacy().find()
    if found is None:
        pytest.skip("no worktree of the starting commit")
    assert legacy_tests.main(["--check", str(TABLE)], worktree=found) == 0, capsys.readouterr().out
