# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/conversion/split_tests.py moves each legacy test whose code is in the engine package into tests/engine/.

Each case on the rule uses a made-up test file as text. One case runs the tool
on a small repository in a temporary folder, and the last case holds the rule
on this repository: no legacy test file holds a test that could move.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import subprocess
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "conversion" / "split_tests.py"
MOVED = {"geom", "const"}

SOURCE = '''"""Tests of the geometry."""
from __future__ import annotations

import math
import os
from unittest.mock import patch

import pytest

from custom_components.padspan_ha import geom, store
from custom_components.padspan_ha.const import LIMIT
from custom_components.padspan_ha.store import Store
from tests.conftest import MockHass

SIDE = 2.0
PLACE = os.path.join("custom_components", "padspan_ha")


def _square(side):
    return geom.area(side, side)


def _saved(side):
    return Store().save(_square(side))


@pytest.fixture
def unit():
    return 1.0


# The area of a square.
@pytest.mark.parametrize("side", [1.0, 2.0])
def test_a_square_has_its_area(side, unit):
    assert _square(side) == side * side * unit


def test_the_limit_is_a_number():
    assert math.isfinite(LIMIT)


def test_a_patch_names_the_moved_module(monkeypatch, tmp_path):
    with patch("custom_components.padspan_ha.geom.area", return_value=SIDE):
        assert geom.area(1, 1) == SIDE


def test_an_import_inside_of_a_moved_module():
    from custom_components.padspan_ha.geom import area
    assert area(1, 1) == 1


def test_the_store_saves():
    assert Store().save(1)


def test_a_helper_that_stays_keeps_its_test():
    assert _saved(SIDE)


def test_an_import_inside_of_legacy_code():
    from custom_components.padspan_ha import telemetry
    assert telemetry


def test_a_text_names_a_legacy_module():
    with patch("custom_components.padspan_ha.store.Store.save"):
        pass


def test_a_fixture_of_the_legacy_suite(mock_hass):
    assert mock_hass


def test_the_source_file():
    assert __file__


def test_a_path_of_the_legacy_tree():
    assert PLACE


class TestGeometry:
    def test_a_method(self):
        assert geom.area(2, 3) == 6
'''


def _load():
    spec = importlib.util.spec_from_file_location("split_tests", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module     # a dataclass looks its module up by name
    spec.loader.exec_module(module)
    return module


tool = _load()


def _split(keep: set[str] = frozenset()):
    return tool.split(SOURCE, "test_geom.py", MOVED, keep)


def test_a_test_that_uses_only_moved_modules_moves_and_each_other_test_stays_with_its_reason() -> None:
    result = _split()
    assert result.moving == ["test_a_square_has_its_area", "test_the_limit_is_a_number", "test_a_patch_names_the_moved_module",
                             "test_an_import_inside_of_a_moved_module", "TestGeometry"]
    reasons = dict(result.staying)
    assert reasons["test_the_store_saves"] == "it uses Store of legacy code"
    assert reasons["test_a_helper_that_stays_keeps_its_test"] == "it uses _saved, which stays"
    assert reasons["test_an_import_inside_of_legacy_code"].startswith("an import of legacy code inside it")
    assert reasons["test_a_text_names_a_legacy_module"].startswith("a text that names a legacy module or path")
    assert reasons["test_a_fixture_of_the_legacy_suite"] == "the fixture mock_hass, which its file does not define"
    assert reasons["test_the_source_file"].startswith("__file__")
    assert reasons["test_a_path_of_the_legacy_tree"] == "it uses PLACE, which stays"


def test_the_engine_half_imports_the_engine_package_and_holds_what_its_tests_use() -> None:
    text = _split().engine_text
    ast.parse(text)
    assert "custom_components" not in text and "MockHass" not in text and "Store" not in text
    assert "from padspan_engine import geom\n" in text
    assert "from padspan_engine.const import LIMIT\n" in text
    assert 'patch("padspan_engine.geom.area"' in text
    assert "from padspan_engine.geom import area" in text
    assert "def _square(side):" in text and "def unit():" in text and "SIDE = 2.0" in text
    assert "def _saved(" not in text and "PLACE" not in text and "import os" not in text
    assert text.startswith('"""Tests of the geometry."""\nfrom __future__ import annotations\n')


def test_a_comment_and_each_decorator_above_a_test_go_with_it() -> None:
    result = _split()
    block = ["# The area of a square.", '@pytest.mark.parametrize("side", [1.0, 2.0])', "def test_a_square_has_its_area(side, unit):"]
    assert "\n".join(block) in result.engine_text
    assert "# The area of a square." not in result.legacy_text and "parametrize" not in result.legacy_text


def test_the_legacy_half_loses_the_moved_tests_and_nothing_else() -> None:
    result = _split()
    ast.parse(result.legacy_text)
    for name in result.moving:
        assert f"def {name}(" not in result.legacy_text and f"class {name}" not in result.legacy_text
    for name, _why in result.staying:
        assert f"def {name}(" in result.legacy_text
    assert "from custom_components.padspan_ha import geom, store" in result.legacy_text
    assert "def _square(side):" in result.legacy_text and "def unit():" in result.legacy_text


def test_each_test_is_in_one_half_and_in_one_half_only() -> None:
    result = _split()
    before = [n.name for n in ast.parse(SOURCE).body if tool.is_test(n)]
    assert sorted(before) == sorted([*result.moving, *[name for name, _why in result.staying]])


def test_the_keep_option_leaves_a_test_in_its_legacy_file() -> None:
    result = _split({"test_geom.py::test_the_limit_is_a_number"})
    assert "test_the_limit_is_a_number" not in result.moving
    assert dict(result.staying)["test_the_limit_is_a_number"] == "kept by the option --keep"


AUTOUSE = '''import pytest

from custom_components.padspan_ha import geom
{more}

@pytest.fixture(autouse=True)
def _every_side_is_two(monkeypatch):
    monkeypatch.setattr(geom, "SIDE", {value})


def test_the_area():
    assert geom.area(geom.SIDE, 1) == 2
'''


def test_an_autouse_fixture_goes_with_the_moved_tests_of_its_file() -> None:
    result = tool.split(AUTOUSE.format(more="", value="2"), "test_auto.py", MOVED)
    assert result.moving == ["test_the_area"]
    assert "@pytest.fixture(autouse=True)\ndef _every_side_is_two(monkeypatch):" in result.engine_text
    assert 'monkeypatch.setattr(geom, "SIDE", 2)' in result.engine_text


def test_a_test_stays_when_an_autouse_fixture_of_its_file_stays() -> None:
    source = AUTOUSE.format(more="from custom_components.padspan_ha.store import Store\n", value="Store")
    result = tool.split(source, "test_auto.py", MOVED)
    assert result.moving == [] and result.engine_text == ""
    assert dict(result.staying)["test_the_area"] == "the autouse fixture _every_side_is_two of its file, which stays"


def test_a_moved_test_sets_the_engine_attribute_where_the_legacy_test_set_hass() -> None:
    source = ('from custom_components.padspan_ha import geom\n\n\n'
              'def test_a_store_made_with_new():\n'
              '    hass = object()\n'
              '    store = geom.Store.__new__(geom.Store)\n'
              '    store.hass = hass                      # the hass object of the test\n'
              '    store.hass.data = {"hass": 1}\n'
              '    assert geom.height(store) == 1.0 and store.hass is hass\n')
    text = tool.split(source, "test_store.py", MOVED).engine_text
    assert "    hass = object()\n" in text, "a local name stays"
    assert "    store.engine = hass                      # the hass object of the test\n" in text
    assert '    store.engine.data = {"hass": 1}\n' in text and "store.engine is hass" in text
    assert ".hass" not in text
    assert tool.engine_attribute("") == "" and tool.engine_attribute("x = (\n") == "x = (\n"
    # A stand-in for an object of the moved code, made with the attribute's name as a keyword. A keyword of
    # another call stays, and so does a comparison and a name inside a nested call.
    stand_in = tool.engine_attribute("me = SimpleNamespace(hass=None, other=make(hass=1), same=hass == 2)\n"
                                     "them = types.SimpleNamespace(\n    hass=object(),\n)\nrun(hass=me)\n")
    assert stand_in == ("me = SimpleNamespace(engine=None, other=make(hass=1), same=hass == 2)\n"
                        "them = types.SimpleNamespace(\n    engine=object(),\n)\nrun(hass=me)\n")
    # A class that kept the object under a private name: the moved module keeps it as `_engine`.
    private = tool.engine_attribute("r._hass = stand_in\nr._hass.data = {}\n_hass = 1\n")
    assert private == "r._engine = stand_in\nr._engine.data = {}\n_hass = 1\n"


HELD = '''from custom_components.padspan_ha import geom
from custom_components.padspan_ha.geom import area, perimeter


def test_the_area():
    assert area(1, 2) == 2


def test_the_perimeter():
    assert perimeter(1, 2) == 6


def test_the_part_that_the_bridge_keeps():
    assert geom.fetch("x")
'''


def test_a_name_that_the_engines_file_of_a_moved_module_does_not_hold_keeps_its_test() -> None:
    result = tool.split(HELD, "test_held.py", MOVED, held={"geom": {"area"}, "const": set()})
    assert result.moving == ["test_the_area"]
    reasons = dict(result.staying)
    assert reasons["test_the_perimeter"] == "it uses perimeter of legacy code"
    assert reasons["test_the_part_that_the_bridge_keeps"] == "it uses geom.fetch, which the engine's geom.py does not hold"
    assert "from padspan_engine.geom import area\n" in result.engine_text
    assert "perimeter" not in result.engine_text and "fetch" not in result.engine_text
    # With no table of the names, each test of a moved module moves, as before.
    assert tool.split(HELD, "test_held.py", MOVED).moving == ["test_the_area", "test_the_perimeter", "test_the_part_that_the_bridge_keeps"]


HELD_INSIDE = '''def test_the_area():
    from custom_components.padspan_ha.geom import area
    assert area(1, 2) == 2


def test_a_name_that_the_bridge_keeps():
    from custom_components.padspan_ha.geom import fetch
    assert fetch("x")


def test_the_module_by_its_name():
    from custom_components.padspan_ha import geom
    assert geom.fetch("x") and geom.area(1, 2)


def test_the_module_by_an_import_with_another_name():
    import custom_components.padspan_ha.geom as shapes
    assert shapes.KEYS


def test_the_module_with_names_that_the_engine_holds():
    from custom_components.padspan_ha import geom
    assert geom.area(1, 2) == 2
'''


HELPERS = '''"""Tests with a helper of each suite."""
from tests.engine.store_fakes import maps_store_with
from tests.conftest import MockHass
from tests.views_mjs import copy_views

from custom_components.padspan_ha import geom


def test_with_a_helper_of_the_engines_tests():
    assert geom.area(maps_store_with([])) == 0


def test_with_a_stand_in_of_the_legacy_suite():
    assert geom.area(MockHass()) == 0


def test_with_a_helper_of_the_legacy_tests():
    assert geom.area(copy_views()) == 0
'''


def test_a_helper_module_of_the_engines_tests_lets_a_test_move_and_a_legacy_helper_keeps_it() -> None:
    result = tool.split(HELPERS, "test_helpers.py", MOVED, held={"geom": {"area"}, "const": set()})
    assert result.moving == ["test_with_a_helper_of_the_engines_tests"]
    assert "from tests.engine.store_fakes import maps_store_with" in result.engine_text
    assert "MockHass" not in result.engine_text and "copy_views" not in result.engine_text
    assert {name for name, _why in result.staying} == {"test_with_a_stand_in_of_the_legacy_suite", "test_with_a_helper_of_the_legacy_tests"}


def test_an_import_inside_a_test_counts_as_one_at_the_files_top() -> None:
    """A test function often imports the module in its own body. With a module that has a file on each side, such a
    test stays when it names what the bridge keeps. The splitter moved four tests of the bridge's settings before it
    had this rule, and each one would fail in the engine's suite for a name that is not there."""
    result = tool.split(HELD_INSIDE, "test_held_inside.py", MOVED, held={"geom": {"area"}, "const": set()})
    assert result.moving == ["test_the_area", "test_the_module_with_names_that_the_engine_holds"]
    reasons = dict(result.staying)
    assert reasons["test_a_name_that_the_bridge_keeps"] == "it uses fetch, which the engine's geom.py does not hold"
    assert reasons["test_the_module_by_its_name"] == "it uses geom.fetch, which the engine's geom.py does not hold"
    assert reasons["test_the_module_by_an_import_with_another_name"] == "it uses shapes.KEYS, which the engine's geom.py does not hold"


def test_the_names_of_a_moved_module_are_what_its_engine_file_binds_at_its_top_level(tmp_path) -> None:
    root = _repository(tmp_path)
    package = root / "custom_components" / "padspan_ha" / "engine" / "padspan_engine"
    (package / "geom.py").write_text("import math\nSIDE = 2.0\n\n\ndef area(a, b):\n    inner = a * b\n    return inner\n\n\nclass Shape:\n    pass\n",
                                     encoding="utf-8")
    assert tool.held_names(root, {"geom"}) == {"geom": {"math", "SIDE", "area", "Shape"}}


def test_a_row_of_the_kept_table_leaves_a_test_in_its_legacy_file_with_the_rows_reason(tmp_path, capsys) -> None:
    root = _repository(tmp_path)
    table = root / tool.KEPT_TABLE
    table.parent.mkdir(parents=True, exist_ok=True)
    table.write_text(json.dumps({"kept": [{"test": "test_whole.py::test_area", "why": "the bridge gets this rule"}]}), encoding="utf-8")
    assert tool.kept_tests(root) == {"test_whole.py::test_area": "kept by tests-kept.json: the bridge gets this rule"}
    assert tool.main(["--why", "test_whole.py"], root=root) == 0
    out = capsys.readouterr().out
    assert "STAYS test_whole.py: 0 move, 1 stay" in out and "test_area stays: kept by tests-kept.json: the bridge gets this rule" in out


def test_each_row_of_this_repositorys_kept_table_names_a_test_that_a_legacy_file_holds() -> None:
    rows = tool.kept_tests(tool.ROOT)
    assert rows, "the table holds no row"
    for test in rows:
        file_name, name = test.split("::")
        assert f"def {name}(" in (tool.ROOT / "tests" / file_name).read_text(encoding="utf-8"), test


def test_a_file_is_looked_at_only_when_it_names_a_moved_module_other_than_const() -> None:
    assert tool.names_moved_module("from custom_components.padspan_ha import geom\n", MOVED)
    assert tool.names_moved_module("from custom_components.padspan_ha import (store,\n    geom as g)\n", MOVED)
    assert tool.names_moved_module("import custom_components.padspan_ha.geom\n", MOVED)
    assert not tool.names_moved_module("from custom_components.padspan_ha.const import LIMIT\n", MOVED)
    assert not tool.names_moved_module("from custom_components.padspan_ha import store\n", MOVED)


def test_a_taken_name_in_the_engine_tests_gives_the_next_part_name(tmp_path) -> None:
    assert tool.target_for(tmp_path, "test_geom.py") == tmp_path / "test_geom.py"
    (tmp_path / "test_geom.py").write_text("", encoding="utf-8")
    assert tool.target_for(tmp_path, "test_geom.py") == tmp_path / "test_geom_part2.py"
    (tmp_path / "test_geom_part2.py").write_text("", encoding="utf-8")
    assert tool.target_for(tmp_path, "test_geom.py") == tmp_path / "test_geom_part3.py"


def _repository(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    files = {
        "tools/conversion/tables/closure.json": json.dumps({"modules": {"geom": {}, "const": {}, "store": {}}}),
        "custom_components/padspan_ha/engine/padspan_engine/geom.py": "def area(a, b):\n    return a * b\n",
        "custom_components/padspan_ha/engine/padspan_engine/const.py": "LIMIT = 1.0\n",
        "custom_components/padspan_ha/engine/padspan_engine/process.py": "",
        "custom_components/padspan_ha/store.py": "class Store:\n    pass\n",
        "tests/engine/keep.txt": "",
        "tests/test_geom.py": SOURCE,
        "tests/test_whole.py": "from custom_components.padspan_ha import geom\n\n\ndef test_area():\n    assert geom.area(1, 2) == 2\n",
        "tests/test_store.py": "from custom_components.padspan_ha.store import Store\n\n\ndef test_store():\n    assert Store\n",
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    for command in (["init", "-q"], ["config", "user.email", "user@example.invalid"], ["config", "user.name", "t"],
                    ["config", "core.autocrlf", "false"], ["add", "-A"], ["commit", "-q", "-m", "x"]):
        subprocess.run(["git", "-C", str(root), *command], check=True, capture_output=True)
    return root


def test_the_moved_modules_are_the_legacy_names_that_the_engine_package_holds(tmp_path) -> None:
    assert tool.moved_modules(_repository(tmp_path)) == {"geom", "const"}


def test_a_run_without_apply_changes_nothing_and_a_run_with_apply_moves_the_tests(tmp_path, capsys) -> None:
    root = _repository(tmp_path)
    assert tool.main([], root=root) == 0
    out = capsys.readouterr().out
    assert "SPLIT test_geom.py: 5 move, 7 stay" in out and "WHOLE test_whole.py: 1 move, 0 stay" in out
    assert "would move: 6 tests, from 1 files that move whole and 1 files that split" in out
    assert (root / "tests" / "test_whole.py").exists() and not (root / "tests" / "engine" / "test_geom.py").exists()

    assert tool.main(["--apply"], root=root) == 0
    assert "moved: 6 tests" in capsys.readouterr().out
    assert not (root / "tests" / "test_whole.py").exists()
    assert "from padspan_engine import geom" in (root / "tests" / "engine" / "test_whole.py").read_text(encoding="utf-8")
    assert "test_a_square_has_its_area" in (root / "tests" / "engine" / "test_geom.py").read_text(encoding="utf-8")
    assert "test_a_square_has_its_area" not in (root / "tests" / "test_geom.py").read_text(encoding="utf-8")
    assert (root / "tests" / "test_store.py").read_text(encoding="utf-8").startswith("from custom_components.padspan_ha.store import Store")
    status = subprocess.run(["git", "-C", str(root), "status", "--porcelain"], capture_output=True, text=True, check=True).stdout
    assert "tests/test_whole.py -> tests/engine/test_whole.py" in status, status

    assert tool.main([], root=root) == 0
    assert "would move: 0 tests" in capsys.readouterr().out


def test_why_prints_the_reason_of_each_test_that_stays(tmp_path, capsys) -> None:
    root = _repository(tmp_path)
    assert tool.main(["--why", "test_geom.py"], root=root) == 0
    out = capsys.readouterr().out
    assert "test_the_store_saves stays: it uses Store of legacy code" in out and "test_whole.py" not in out


def test_no_legacy_test_file_of_this_repository_holds_a_test_that_could_move(capsys) -> None:
    assert len(tool.moved_modules()) >= 32
    assert tool.main([]) == 0
    assert "would move: 0 tests, from 0 files that move whole and 0 files that split" in capsys.readouterr().out


def test_each_import_of_a_test_module_in_this_repository_names_a_file() -> None:
    """A test file that moves into tests/engine/ takes its helpers with it. A legacy test that still imports the old
    name cannot load. The splitter also reads that import as a helper of the legacy tests, so the test never moves."""
    missing = []
    for path in sorted((ROOT / "tests").rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)      # a legacy file's own text
            tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 0 and (node.module or "").split(".")[0] == "tests":
                names = [node.module]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names if alias.name.split(".")[0] == "tests"]
            else:
                continue
            for name in names:
                target = ROOT.joinpath(*name.split("."))
                if not target.with_suffix(".py").is_file() and not target.is_dir():
                    missing.append(f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: {name}")
    assert missing == []
