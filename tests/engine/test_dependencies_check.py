# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/dependencies/check_weaknesses.py finds each weakness that PyPI names, with made-up answers. No test asks PyPI."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "dependencies" / "check_weaknesses.py"


@pytest.fixture(scope="module")
def check():
    spec = importlib.util.spec_from_file_location("check_weaknesses", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_each_pin_is_read(check) -> None:
    text = "# a comment\nFirst==1.2.3  # why\n\nsecond[extra]==4.0 ; python_version > '3'\nthird>=1\n"
    assert list(check.pins(text)) == [("First", "1.2.3"), ("second", "4.0"), ("third>=1", None)]


def test_a_weakness_gives_one_line_and_a_withdrawn_one_gives_none(check) -> None:
    answers = {
        "weak": {
            "vulnerabilities": [
                {"id": "MADE-UP-1", "fixed_in": ["1.1", "2.0"], "summary": "It is weak."},
                {"id": "MADE-UP-2", "fixed_in": [], "summary": None, "details": "The first line.\nMore."},
                {"id": "MADE-UP-3", "fixed_in": ["1.1"], "withdrawn": "2026-01-02T03:04:05Z"},
            ]
        },
        "sound": {"vulnerabilities": []},
    }
    asked = []

    def ask(name: str, version: str) -> dict:
        asked.append((name, version))
        return answers[name]

    assert check.findings("weak==1.0\nsound==3\nloose\n", ask) == [
        "weak 1.0: MADE-UP-1, fixed in 1.1, 2.0: It is weak.",
        "weak 1.0: MADE-UP-2, fixed in no version: The first line.",
        "loose: not a pin such as `name==1.2.3`, so nothing can be checked",
    ]
    assert asked == [("weak", "1.0"), ("sound", "3")]


@pytest.mark.parametrize(("entries", "code"), [([], 0), ([{"id": "MADE-UP-1"}], 1)])
def test_the_exit_code_says_what_was_found(check, monkeypatch, tmp_path, entries, code) -> None:
    file = tmp_path / "pins.txt"
    file.write_text("weak==1.0\n", encoding="utf-8")
    monkeypatch.setattr(check, "ask_pypi", lambda name, version: {"vulnerabilities": entries})
    assert check.main([str(file)]) == code


def test_no_answer_is_no_pass(check, monkeypatch, capsys) -> None:
    def ask(name: str, version: str) -> dict:
        raise TimeoutError("made up")

    monkeypatch.setattr(check, "ask_pypi", ask)
    assert check.main([]) == 2
    assert "NO ANSWER" in capsys.readouterr().out


def test_the_repository_pins_each_package_of_its_tests(check) -> None:
    found = dict(check.pins((ROOT / "requirements_test.txt").read_text(encoding="utf-8")))
    assert found
    assert None not in found.values()
