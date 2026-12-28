# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each websocket command of the integration's folder keeps the schema that it has at the starting commit.

A command's handler moves into the engine package, and its decorator stays in the integration's file: the bridge
checks each message against the schema before it forwards the command. So a schema is a rule that a move must not
change. No engine test calls a handler through its schema, and each legacy test that does so needs Home Assistant.

The comparison is of text. A schema's text is the decorator's first argument as `ast.unparse` gives it, so the layout
of the source does not count. A name inside a schema that its file assigns at module level adds its value's text, and
so does a name inside that value. A name that the file imports from another file of the folder is read in that file,
so a constant that moved into the engine package compares by its value. A function or a class adds its own text, and
no name inside it. A name from outside the folder, such as `vol` or `str`, adds nothing.
"""
from __future__ import annotations

import ast
from functools import lru_cache
from pathlib import Path

from tests.legacy_worktree import WORKTREE, needs_legacy_worktree

ROOT = Path(__file__).resolve().parents[1]
FOLDER = Path("custom_components") / "padspan_ha"


@lru_cache(maxsize=None)
def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _imported_from(path: Path, node: ast.ImportFrom) -> Path | None:
    """The file of the folder that a relative import names, or None for a package and for a file that is absent. A
    module that moved whole into the engine package keeps its name there, and an integration's file names it at its old
    place until the bridge's imports take their form in Phase 3. So an absent file is looked for in the engine package."""
    if not node.level or not node.module:
        return None
    base = path.parent
    for _ in range(node.level - 1):
        base = base.parent
    parts = node.module.split(".")
    for target in (base.joinpath(*parts).with_suffix(".py"), base.joinpath("engine", "padspan_engine", *parts).with_suffix(".py")):
        if target.is_file():
            return target
    return None


def _value(path: Path, name: str, seen: set[tuple[Path, str]]) -> list[str]:
    """The lines that a module-level name of a file adds to a schema's text: its value, and each name inside it."""
    if (path, name) in seen:
        return []
    seen.add((path, name))
    assigned: ast.expr | None = None
    source: tuple[Path, str] | None = None
    for node in _tree(path).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            assigned = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name and node.value is not None:
            assigned = node.value
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
            return [ast.unparse(node)]
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                target = _imported_from(path, node)
                if (alias.asname or alias.name) == name and target is not None:
                    source = (target, alias.name)
    if assigned is not None:
        return [f"{name} = {ast.unparse(assigned)}", *_names(path, assigned, seen)]
    if source is not None:
        lines = _value(source[0], source[1], seen)
        return [line.replace(f"{source[1]} = ", f"{name} = ", 1) if i == 0 else line for i, line in enumerate(lines)]
    return []


def _names(path: Path, node: ast.AST, seen: set[tuple[Path, str]]) -> list[str]:
    lines: list[str] = []
    for name in sorted({n.id for n in ast.walk(node) if isinstance(n, ast.Name)}):
        lines += _value(path, name, seen)
    return lines


def schemas(folder: Path) -> dict[str, str]:
    """{the command's type: its schema's text} for each websocket command in a file of the folder. The engine
    package's files hold no such decorator, and a file of it is read only for a name that a schema imports."""
    out: dict[str, str] = {}
    for path in sorted(folder.glob("*.py")):
        for node in ast.walk(_tree(path)):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if not (isinstance(dec, ast.Call) and ast.unparse(dec.func).endswith("websocket_command") and dec.args):
                    continue
                schema = dec.args[0]
                kind = next((value.value for key, value in zip(getattr(schema, "keys", []), getattr(schema, "values", []))
                             if isinstance(key, ast.Constant) and key.value == "type" and isinstance(value, ast.Constant)), None)
                key = kind or f"{path.name}:{node.name}"
                assert key not in out, f"{key} has two handlers"
                out[key] = "\n".join([ast.unparse(schema), *_names(path, schema, set())])
    return out


@needs_legacy_worktree
def test_each_command_keeps_the_schema_of_the_starting_commit() -> None:
    then, now = schemas(WORKTREE / FOLDER), schemas(ROOT / FOLDER)
    assert then, "the starting commit holds no websocket command"
    assert sorted(now) == sorted(then), "a command left the integration's folder, or a new one is there"
    changed = {key: (then[key], now[key]) for key in then if then[key] != now[key]}
    assert not changed, "\n".join(f"{key}\n  starting commit: {a}\n  now:             {b}" for key, (a, b) in sorted(changed.items()))


def test_a_schemas_text_holds_each_name_that_it_reads(tmp_path) -> None:
    """A made-up folder: a schema with a constant of its file, a constant that its file imports from a file of a
    package below it under another name, a constant of a module that moved whole into that package, a function, and a
    name from outside the folder."""
    folder = tmp_path / "padspan_ha"
    inner = folder / "engine" / "padspan_engine"
    inner.mkdir(parents=True)
    (inner / "rules.py").write_text("ROOMS_MAX = 12\nSHAPES = ('box', 'ring')\n", encoding="utf-8")
    (folder / "ws_rooms.py").write_text(
        "import voluptuous as vol\n"
        "from homeassistant.components import websocket_api\n"
        "from .engine.padspan_engine.rules import SHAPES as KINDS\n"
        "from .rules import ROOMS_MAX\n"
        "_NAMES = vol.All([str], vol.Length(max=ROOMS_MAX))\n"
        "def _finite(value):\n"
        "    return float(value)\n"
        "@websocket_api.websocket_command({'type': 'padspan_ha/rooms_put', vol.Required('names'): _NAMES,\n"
        "                                  vol.Optional('kind'): vol.In(KINDS), vol.Optional('size'): _finite})\n"
        "async def ws_rooms_put(hass, connection, msg):\n"
        "    return None\n", encoding="utf-8")
    text = schemas(folder)["padspan_ha/rooms_put"]
    assert text.split("\n") == [
        "{'type': 'padspan_ha/rooms_put', vol.Required('names'): _NAMES, vol.Optional('kind'): vol.In(KINDS), vol.Optional('size'): _finite}",
        "KINDS = ('box', 'ring')",
        "_NAMES = vol.All([str], vol.Length(max=ROOMS_MAX))",
        "ROOMS_MAX = 12",
        "def _finite(value):",
        "    return float(value)",
    ]
