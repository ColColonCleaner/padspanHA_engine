# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/conversion/hass_to_engine.py gives the Home Assistant object of a moved module its engine name."""
from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "conversion" / "hass_to_engine.py"
ENGINE_DIR = ROOT / "custom_components" / "padspan_ha" / "engine"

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
        self.hass.services.async_call("light", "turn_on")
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
    assert by_hand == [(11, 'the text "hass" may name the attribute, which is `engine` now'),
                       (17, "engine.services is nothing that an Engine gives")]


def test_an_engine_gives_each_name_that_the_tool_leaves_as_it_is(tmp_path, monkeypatch) -> None:
    monkeypatch.syspath_prepend(str(ENGINE_DIR))
    from padspan_engine.context import Engine
    from padspan_engine.storage import db
    connection = db.open_database(tmp_path / db.DATABASE_NAME)
    try:
        engine = Engine(database=connection, data_dir=tmp_path)
        # `loop` is a property that raises where no loop runs, so the class answers for it and for each method.
        missing = {name for name in tool.GIVEN if name not in vars(engine) and not hasattr(type(engine), name)}
    finally:
        connection.close()
    assert tool.GIVEN and missing == set(), "the tool says that an Engine gives a name that it does not have"


TYPED = '''from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.core import HomeAssistant, callback


def setup(hass: HomeAssistant) -> "HomeAssistant":
    from homeassistant.helpers import area_registry  # noqa: PLC0415
    return hass
'''


def test_the_type_of_the_object_changes_with_its_name_and_each_other_import_is_named() -> None:
    text, changed, by_hand = tool.rename(TYPED)
    lines = text.splitlines()
    assert lines[0] == "from .context import Engine"
    assert lines[5] == 'def setup(engine: Engine) -> "HomeAssistant":', "a name in a text stays"
    assert lines[2] == "from homeassistant.core import Engine, callback", "a line with a second name needs a person"
    assert changed == [1, 3, 6, 8]
    assert by_hand == [(2, "an import from homeassistant.helpers.storage, and the engine imports no such module"),
                       (3, "an import from homeassistant.core, and the engine imports no such module"),
                       (7, "an import from homeassistant.helpers, and the engine imports no such module")]
    with pytest.raises(tool.Refused, match="already uses the name Engine"):
        tool.rename("from .context import Engine\n\n\ndef run(hass):\n    return hass\n")


def test_a_text_that_names_the_attribute_is_named_for_a_change_by_hand() -> None:
    """`getattr(self, "hass", None)` reads the attribute by a text. After the rename the object has no such attribute,
    and the line gets None with no error."""
    source = ('class Store:\n'
              '    def keys(self):\n'
              '        return moved_keys(getattr(self, "hass", None))\n'
              '\n'
              '    def ready(self):\n'
              "        return hasattr(self, 'hass') and self.hass is not None\n"
              '\n'
              '    def words(self):\n'
              '        return "the hass object"\n')
    text, changed, by_hand = tool.rename(source)
    assert by_hand == [(3, 'the text "hass" may name the attribute, which is `engine` now'),
                       (6, 'the text "hass" may name the attribute, which is `engine` now')]
    assert 'getattr(self, "hass", None)' in text, "the tool changes no text"
    assert "self.engine is not None" in text and changed == [6]


def test_a_private_name_of_the_object_changes_too() -> None:
    """A class that keeps the object as `self._hass` keeps it as `self._engine`, and the tool names what it reads."""
    source = ('class Resolver:\n'
              '    def __init__(self, hass):\n'
              '        self._hass = hass\n'
              '\n'
              '    def entries(self):\n'
              '        own = self._hass.data.get("x")\n'
              '        return own, self._hass.services.async_call("light", "turn_on"), getattr(self, "_hass", None)\n')
    text, changed, by_hand = tool.rename(source)
    assert "self._engine = engine\n" in text and 'self._engine.data.get("x")' in text and "_hass" not in text.replace('"_hass"', "")
    assert changed == [2, 3, 6, 7]
    assert by_hand == [(7, "_engine.services is nothing that an Engine gives"),
                       (7, 'the text "_hass" may name the attribute, which is `_engine` now')]
    with pytest.raises(tool.Refused):
        tool.rename("class A:\n    def __init__(self, hass):\n        self._engine = hass\n")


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
    assert "WOULD CHANGE" in out and "7 lines" in out and "BY HAND line 17: engine.services" in out
    assert path.read_text(encoding="utf-8") == SOURCE
    assert tool.main(["--apply", str(path)]) == 0
    assert "CHANGED" in capsys.readouterr().out
    assert "hass" not in {n.id for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(n, ast.Name)}
    assert b"\r" not in path.read_bytes()
