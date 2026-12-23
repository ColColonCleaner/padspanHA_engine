# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/conversion/hass_to_engine.py gives the Home Assistant object of a moved module its engine name."""
from __future__ import annotations

import ast
import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "conversion" / "hass_to_engine.py"

SOURCE = '''"""A module that takes hass."""
from .const import DOMAIN


class Store:
    def __init__(self, hass):
        self.hass = hass                     # the hass object stays in this comment

    def timeout(self, hass=None):
        st = (hass or self.hass).data.get(DOMAIN, {}).get("settings")
        return st.data["timeout"] if st else "hass"

    async def load(self):
        return await self.hass.async_add_executor_job(open, "file")

    def fire(self):
        self.hass.bus.async_fire("event")
        return make(hass=self.hass, chassis=1)
'''


def _load():
    spec = importlib.util.spec_from_file_location("hass_to_engine", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool = _load()


def test_each_name_of_the_code_changes_and_no_text_does() -> None:
    text, changed, _by_hand = tool.rename(SOURCE)
    ast.parse(text)
    assert "def __init__(self, engine):" in text and "self.engine = engine " in text
    assert "(engine or self.engine).data.get(DOMAIN, {})" in text and "make(engine=self.engine, chassis=1)" in text
    assert '"""A module that takes hass."""' in text and "# the hass object stays in this comment" in text and 'else "hass"' in text
    assert changed == [6, 7, 9, 10, 14, 17, 18]
    names = {node.id for node in ast.walk(ast.parse(text)) if isinstance(node, ast.Name)}
    names |= {node.attr for node in ast.walk(ast.parse(text)) if isinstance(node, ast.Attribute)}
    names |= {arg.arg for node in ast.walk(ast.parse(text)) if isinstance(node, ast.arguments) for arg in node.args}
    assert "hass" not in names and "chassis" not in names


def test_a_line_stays_where_it_was_so_the_file_differs_only_in_the_name() -> None:
    text, changed, _by_hand = tool.rename(SOURCE)
    before, after = SOURCE.splitlines(), text.splitlines()
    assert len(before) == len(after)
    differing = [number for number, (a, b) in enumerate(zip(after, before), start=1) if a != b]
    assert differing == changed
    assert after[6] == "        self.engine = engine                     # the hass object stays in this comment"


def test_a_read_that_the_engine_does_not_give_is_named_for_a_change_by_hand() -> None:
    _text, _changed, by_hand = tool.rename(SOURCE)
    assert by_hand == [(17, "bus")]
    context = (ROOT / "custom_components" / "padspan_ha" / "engine" / "padspan_engine" / "context.py").read_text(encoding="utf-8")
    tree = ast.parse(context)
    engine = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Engine")
    has = {n.name for n in engine.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    has |= {n.target.id for n in engine.body if isinstance(n, ast.AnnAssign)}
    assert tool.GIVEN <= has, "the tool says that an Engine gives a name that it does not have"
    assert dataclasses  # the Engine is a dataclass, and its fields are its annotated names


def test_a_file_that_already_uses_the_engine_name_is_refused(tmp_path, capsys) -> None:
    with pytest.raises(tool.Refused, match="already uses the name engine"):
        tool.rename("def run(hass, engine):\n    return hass\n")
    path = tmp_path / "both.py"
    path.write_text("def run(hass, engine):\n    return hass\n", encoding="utf-8")
    assert tool.main([str(path)]) == 1
    assert "REFUSED" in capsys.readouterr().out


def test_a_run_without_apply_changes_nothing_and_a_run_with_apply_writes(tmp_path, capsys) -> None:
    path = tmp_path / "store.py"
    path.write_text(SOURCE, encoding="utf-8", newline="\n")
    assert tool.main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "WOULD CHANGE" in out and "7 lines" in out and "BY HAND line 17: engine.bus" in out
    assert path.read_text(encoding="utf-8") == SOURCE
    assert tool.main(["--apply", str(path)]) == 0
    assert "CHANGED" in capsys.readouterr().out
    assert "hass" not in {n.id for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(n, ast.Name)}
    assert b"\r" not in path.read_bytes()
