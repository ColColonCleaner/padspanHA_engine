# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The check that runs each legacy test that can run (tools/conversion/legacy_tests.py)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools" / "conversion"
sys.path.insert(0, str(TOOLS))

import legacy_tests  # noqa: E402

TABLE = TOOLS / "tables" / "legacy-tests-waiting.json"
HA_GONE = "tests/test_a.py:3: in <module>\n    import homeassistant.core\nE   ModuleNotFoundError: No module named 'homeassistant'\n"
LEGACY_GONE = "E   ModuleNotFoundError: No module named 'custom_components.padspan_ha.const'\n"


def test_an_import_of_home_assistant_or_of_the_legacy_integration_is_a_wait_and_no_other_failure_is() -> None:
    for text in (HA_GONE, LEGACY_GONE, "E   KeyError: 'homeassistant.components.sensor'\n",
                 "E   ImportError: cannot import name 'DOMAIN' from 'custom_components.padspan_ha.const' (unknown location)\n",
                 "E       ModuleNotFoundError: No module named 'homeassistant.helpers'\n"):
        assert legacy_tests.is_import_wait(text), text
    for text in (
        # An import of any other module is a fault of the step that broke it.
        "E   ModuleNotFoundError: No module named 'padspan_engine.no_such_module'\n",
        "E   ModuleNotFoundError: No module named 'homeassistant_stand_in'\n",
        "E   ImportError: cannot import name 'window' from 'padspan_engine.perf_sampler'\n",
        # A failure that names Home Assistant in its words is no import.
        "E   AssertionError: the file imports homeassistant: No module named 'homeassistant'\n",
        "    raise ModuleNotFoundError(\"No module named 'homeassistant'\")\nE   AssertionError: assert 1 == 2\n",
        "E   FileNotFoundError: [Errno 2] No such file or directory: 'custom_components/padspan_ha/const.py'\n",
        "",
    ):
        assert not legacy_tests.is_import_wait(text), text


def test_a_table_key_covers_its_test_its_file_and_each_parameter_and_no_other_test() -> None:
    assert legacy_tests.covers("tests/test_a.py", "tests/test_a.py")
    assert legacy_tests.covers("tests/test_a.py", "tests/test_a.py::test_one")
    assert legacy_tests.covers("tests/test_a.py::test_one", "tests/test_a.py::test_one[first]")
    assert not legacy_tests.covers("tests/test_a.py::test_one", "tests/test_a.py::test_one_more")
    assert not legacy_tests.covers("tests/test_a.py", "tests/test_a.pyx::test_one")


def test_each_failure_gets_one_class_and_a_stale_entry_counts_for_the_files_of_the_run_alone() -> None:
    failures = {
        "tests/test_a.py": HA_GONE,
        "tests/test_b.py::test_reads_a_moved_file": "E   FileNotFoundError: no such file\n",
        "tests/test_b.py::test_new_fault": "E   AssertionError: assert 1 == 2\n",
        # A listed test stays listed when its failure is an import.
        "tests/test_c.py::test_listed": LEGACY_GONE,
    }
    waiting = {
        "tests/test_b.py::test_reads_a_moved_file": {"why": "it reads a file that moved", "until": "its module's phase",
                                                     "expects": "FileNotFoundError"},
        # The entry waited for a helper. The test now fails at an import of the legacy integration: another reason.
        "tests/test_c.py::test_listed": {"why": "a reason", "until": "an end", "expects": "cannot import name 'a_helper'"},
        "tests/test_c.py::test_passes_again": {"why": "a reason", "until": "an end", "expects": "a text"},
        "tests/test_d.py::test_not_in_this_run": {"why": "a reason", "until": "an end", "expects": "a text"},
        "tests/test_b.py::test_no_reason": {"why": "", "until": "an end", "expects": "a text"},
        "tests/test_b.py::test_no_text": {"why": "a reason", "until": "an end"},
    }
    result = legacy_tests.judge(failures, waiting, ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py"])
    assert result["imports"] == ["tests/test_a.py"]
    assert result["listed"] == ["tests/test_b.py::test_reads_a_moved_file", "tests/test_c.py::test_listed"]
    assert result["unlisted"] == ["tests/test_b.py::test_new_fault"]
    assert result["stale"] == ["tests/test_b.py::test_no_reason", "tests/test_b.py::test_no_text", "tests/test_c.py::test_passes_again"]
    assert result["no_reason"] == ["tests/test_b.py::test_no_reason", "tests/test_b.py::test_no_text"]
    # A listed test that fails with another text than its entry expects is a fault: the entry must not hide it.
    assert result["other_reason"] == ["tests/test_c.py::test_listed"]
    # A file's entry covers each test of the file, and each one must fail with the expected text.
    whole = legacy_tests.judge(
        {"tests/test_b.py::test_one": "E   ImportError: cannot import name 'a_helper'\n", "tests/test_b.py::test_two": "E   assert 1 == 2\n"},
        {"tests/test_b.py": {"why": "a reason", "until": "an end", "expects": "cannot import name 'a_helper'"}}, ["tests/test_b.py"])
    assert whole["listed"] == ["tests/test_b.py::test_one", "tests/test_b.py::test_two"]
    assert whole["other_reason"] == ["tests/test_b.py::test_two"] and whole["stale"] == []


FILES = {
    "tests/test_passes.py": "def test_one():\n    assert True\n",
    "tests/test_waits_at_import.py": "raise ModuleNotFoundError(\"No module named 'homeassistant'\")\n",
    "tests/test_waits_in_a_test.py": ("def test_one():\n    raise ModuleNotFoundError(\"No module named 'custom_components.padspan_ha.const'\")\n\n\n"
                                      "def test_two():\n    assert True\n"),
    "tests/test_fails.py": "def test_listed():\n    assert 1 == 2\n\n\ndef test_new():\n    assert 3 == 4\n",
    # Neither of these two is a legacy test file.
    "tests/engine/test_engine.py": "def test_one():\n    assert 5 == 6\n",
    "tests/test_conversion_own.py": "def test_one():\n    assert 7 == 8\n",
}
RUN = ("import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import legacy_tests; "
       "sys.exit(legacy_tests.main(sys.argv[3:], root=Path(sys.argv[2])))")


def _run(tmp_path: Path, waiting: dict, *more: str) -> subprocess.CompletedProcess:
    for name, text in FILES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    table = tmp_path / "waiting.json"
    table.write_text(json.dumps({"tests": waiting}), encoding="utf-8")
    return subprocess.run([sys.executable, "-c", RUN, str(TOOLS), str(tmp_path), "--check", str(table), *more],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)


def test_a_run_passes_with_each_failure_in_a_class_and_fails_for_a_new_failure_and_for_a_stale_entry(tmp_path) -> None:
    listed = {"tests/test_fails.py::test_listed": {"why": "a made-up reason", "until": "a made-up end", "expects": "assert 1 == 2"}}
    new = {"tests/test_fails.py::test_new": {"why": "a made-up reason", "until": "a made-up end", "expects": "assert 3 == 4"}}
    done = _run(tmp_path, {**listed, **new}, "--report", str(tmp_path / "report.txt"))
    assert done.returncode == 0, done.stdout[-2000:]
    assert "PASS: 4 legacy test files, 2 tests passed, 0 skipped, 2 wait for an import, 2 wait by the table, 0 unlisted, 0 stale" in done.stdout
    report = (tmp_path / "report.txt").read_text(encoding="utf-8").splitlines()
    assert [line.split("\t")[:2] for line in report] == [
        ["listed", "tests/test_fails.py::test_listed"], ["listed", "tests/test_fails.py::test_new"],
        ["imports", "tests/test_waits_at_import.py"], ["imports", "tests/test_waits_in_a_test.py::test_one"]]

    done = _run(tmp_path, listed)
    assert done.returncode == 1
    assert "FAULT: a failure that is no import wait and that the table does not hold: tests/test_fails.py::test_new" in done.stdout

    done = _run(tmp_path, {**listed, **new,
                           "tests/test_passes.py::test_one": {"why": "a made-up reason", "until": "a made-up end", "expects": "a text"}})
    assert done.returncode == 1
    assert "FAULT: the table holds an entry that covers no failure any more: tests/test_passes.py::test_one" in done.stdout

    # An entry that expects another text than the test's failure holds.
    other = {"tests/test_fails.py::test_new": {"why": "a made-up reason", "until": "a made-up end", "expects": "cannot import name"}}
    done = _run(tmp_path, {**listed, **other})
    assert done.returncode == 1
    assert "FAULT: a listed test fails with another text than its entry expects: tests/test_fails.py::test_new: assert 3 == 4" in done.stdout

    # A run of one file judges that file's entries alone.
    done = _run(tmp_path, {**listed, **new}, "tests/test_passes.py")
    assert done.returncode == 0 and "PASS: 1 legacy test files, 1 tests passed" in done.stdout


def test_the_repositorys_table_gives_each_entry_a_reason_and_an_end_and_the_check_list_holds_the_check() -> None:
    waiting = json.loads(TABLE.read_text(encoding="utf-8"))["tests"]
    files = set(legacy_tests.legacy_files())
    for key, entry in waiting.items():
        assert key.split("::")[0] in files, f"{key} names no legacy test file"
        assert entry["why"].strip() and entry["until"].strip() and entry["expects"].strip(), key
    assert "tests/engine/test_start.py" not in files and "tests/test_conversion_legacy_tests.py" not in files
    checks = json.loads((TOOLS / "checks.json").read_text(encoding="utf-8"))["checks"]
    assert any(check["args"][:2] == ["tools/conversion/legacy_tests.py", "--check"]
               and check["paths"] == ["tools/conversion/tables/legacy-tests-waiting.json"] for check in checks)
