# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/conversion/run_checks.py runs the checks of the conversion phase in work.

The workflow and a local run use the same list, tools/conversion/checks.json.
A list that names a missing path runs nothing, so a moved test file cannot
drop out of the checks without a failure.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "conversion" / "run_checks.py"


def _load():
    spec = importlib.util.spec_from_file_location("run_checks", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_list_names_a_phase_and_at_least_one_check() -> None:
    checks = _load().load_checks()
    assert isinstance(checks["phase"], int)
    assert checks["checks"], "the phase in work has no check"
    for check in checks["checks"]:
        assert check["name"] and check["args"] and check["paths"], check


def test_each_listed_path_exists_in_the_tree() -> None:
    run_checks = _load()
    assert run_checks.missing_paths(run_checks.load_checks()) == []


def test_this_test_file_is_in_the_list() -> None:
    paths = [p for check in _load().load_checks()["checks"] for p in check["paths"]]
    assert "tests/test_conversion_checks.py" in paths


def test_each_test_file_of_the_conversion_and_of_the_parity_tools_is_in_the_list() -> None:
    """A test file that the list does not name runs in no whole run and in no workflow run."""
    paths = {p for check in _load().load_checks()["checks"] for p in check["paths"]}
    found = sorted(p.relative_to(ROOT).as_posix() for pattern in ("test_conversion_*.py", "test_parity_*.py")
                   for p in (ROOT / "tests").glob(pattern))
    assert found and [p for p in found if p not in paths] == []


def test_a_command_is_the_interpreter_then_the_args_then_the_paths() -> None:
    checks = {"phase": 1, "checks": [{"name": "unit", "args": ["-m", "pytest", "-q"], "paths": ["tests/a.py", "tests/b.py"]}]}
    assert _load().commands(checks, python="py") == [("unit", ["py", "-m", "pytest", "-q", "tests/a.py", "tests/b.py"])]


def test_a_missing_path_is_named_and_nothing_runs(tmp_path, capsys) -> None:
    listed = tmp_path / "checks.json"
    listed.write_text(json.dumps({"phase": 1, "checks": [{"name": "unit", "args": ["-m", "pytest"], "paths": ["tests/gone.py"]}]}),
                      encoding="utf-8")
    assert _load().main([], path=listed, root=tmp_path) == 2
    out = capsys.readouterr().out
    assert "MISSING unit: tests/gone.py" in out
    assert "no check ran" in out


def test_list_prints_each_command_and_runs_none(tmp_path, capsys) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "a.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
    listed = tmp_path / "checks.json"
    listed.write_text(json.dumps({"phase": 3, "checks": [{"name": "unit", "args": [], "paths": ["tests/a.py"]}]}), encoding="utf-8")
    assert _load().main(["--list"], path=listed, root=tmp_path) == 0
    assert "phase 3: unit: tests/a.py" in capsys.readouterr().out


def test_a_failing_check_fails_the_run_and_a_passing_one_passes(tmp_path, capsys) -> None:
    (tmp_path / "ok.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    (tmp_path / "bad.py").write_text("raise SystemExit(3)\n", encoding="utf-8")
    listed = tmp_path / "checks.json"
    both = {"phase": 2, "checks": [{"name": "good", "args": [], "paths": ["ok.py"]}, {"name": "broken", "args": [], "paths": ["bad.py"]}]}
    listed.write_text(json.dumps(both), encoding="utf-8")
    assert _load().main([], path=listed, root=tmp_path) == 1
    out = capsys.readouterr().out
    assert "FAILED broken" in out and "FAILED good" not in out
    assert "FAIL: phase 2, 2 checks, 1 failed" in out
    listed.write_text(json.dumps({"phase": 2, "checks": both["checks"][:1]}), encoding="utf-8")
    assert _load().main([], path=listed, root=tmp_path) == 0
    assert "PASS: phase 2, 1 checks, 0 failed" in capsys.readouterr().out


def test_the_workflow_runs_the_same_command() -> None:
    workflow = (ROOT / ".github" / "workflows" / "pytest.yml").read_text(encoding="utf-8")
    assert "python tools/conversion/run_checks.py" in workflow


def test_a_list_that_needs_the_legacy_worktree_runs_nothing_without_it(tmp_path, capsys) -> None:
    (tmp_path / "ok.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    listed = tmp_path / "checks.json"
    listed.write_text(json.dumps({"phase": 1, "legacy_worktree": True, "checks": [{"name": "good", "args": [], "paths": ["ok.py"]}]}),
                      encoding="utf-8")
    run_checks = _load()
    assert run_checks.main([], path=listed, root=tmp_path, worktree=None) == 2
    out = capsys.readouterr().out
    assert "MISSING the worktree of the starting commit" in out and "git worktree add --detach ../starting-commit" in out
    assert "no check ran" in out
    assert run_checks.main([], path=listed, root=tmp_path, worktree=tmp_path) == 0
    assert run_checks.main(["--list"], path=listed, root=tmp_path, worktree=None) == 0


def test_the_phase_in_work_needs_the_legacy_worktree_and_the_workflow_makes_it() -> None:
    run_checks = _load()
    assert run_checks.load_checks().get("legacy_worktree") is True
    workflow = (ROOT / ".github" / "workflows" / "pytest.yml").read_text(encoding="utf-8")
    assert run_checks.legacy().HOW in workflow
    assert "fetch-depth: 0" in workflow
