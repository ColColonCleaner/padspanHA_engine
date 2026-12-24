#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Move each legacy test into tests/engine/ whose code is in the engine package (CONVERSION_PLAN.md, section 2).

    python tools/conversion/split_tests.py                    print what moves and what stays, and change nothing
    python tools/conversion/split_tests.py --why FILE ...     print why each test of those files stays
    python tools/conversion/split_tests.py --apply            move the tests
    python tools/conversion/split_tests.py --keep FILE::TEST  leave that test in its legacy file (repeatable)

A test function or a test class moves when everything that it uses from the
legacy code is in the engine package. It stays when it uses one of these:

    a legacy module that is not in the engine package, by a name or by an import inside the test
    a module `homeassistant`, a helper module of the legacy suite, or a fixture that its file does not define
    a text that names a legacy module or a path of the legacy tree, and `__file__`
    a helper or a fixture of its file that stays for one of these reasons
    an autouse fixture of its file that stays. An autouse fixture that can move goes with the moved tests
    a name of a moved module that the module's file in the engine package does not hold, because the module
    split and the bridge keeps that part
    a row of the table tools/conversion/tables/tests-kept.json, which names a test of a rule that the bridge gets

A file whose tests all move is renamed with `git mv`, so its history follows
it. Another file is split: the moved tests leave it, and tests/engine/ gets a
file with the same name that holds them, each helper that they use, and each
import that they use, with `custom_components.padspan_ha` as `padspan_engine`,
and with each attribute `.hass` as `.engine`, the name that a moved module
gives the object that stood for Home Assistant.
If that name is taken, the new file gets the ending `_partN`.

The tool looks at a test file only when the file names a moved module other
than `const`, because most legacy tests read a constant and test another module.
"""
from __future__ import annotations

import argparse
import ast
import io
import json
import re
import subprocess
import symtable
import sys
import tokenize
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = "custom_components.padspan_ha"
ENGINE = "padspan_engine"
BUILTIN_FIXTURES = {"tmp_path", "tmp_path_factory", "monkeypatch", "capsys", "capfd", "caplog", "request", "recwarn", "self", "cls"}
DOTTED = re.compile(r"custom_components\.padspan_ha(?:\.([a-z_0-9]+))?")
PACKAGE_NAME = re.compile(r"custom_components\.padspan_ha\b")
LEGACY_TOPS = ("homeassistant", "custom_components", "conftest")
ALLOWED_TEST_HELPERS = {"tests.legacy_worktree"}
ENGINE_TEST_HELPERS = "tests.engine."
PATH_PARTS = ("custom_components", "padspan_ha", "www")
KEPT_TABLE = "tools/conversion/tables/tests-kept.json"


@dataclass
class Split:
    moving: list[str]
    staying: list[tuple[str, str]]
    engine_text: str
    legacy_text: str


def moved_modules(root: Path = ROOT) -> set[str]:
    """Each legacy module, by the closure table, that is a file of the engine package now."""
    legacy = set(json.loads((root / "tools" / "conversion" / "tables" / "closure.json").read_text(encoding="utf-8"))["modules"])
    package = root / "custom_components" / "padspan_ha" / "engine" / ENGINE
    return {p.stem for p in package.glob("*.py")} & legacy


def held_names(root: Path, moved: set[str]) -> dict[str, set[str]]:
    """For each moved module, each name that its file in the engine package binds at its top level.

    A legacy module can split: one part moves into the engine, and the part that calls Home Assistant stays with the
    bridge. A test of the second part names something that the engine's file does not hold, so it stays.
    """
    package = root / "custom_components" / "padspan_ha" / "engine" / ENGINE
    held: dict[str, set[str]] = {}
    for module in moved:
        path = package / f"{module}.py"
        table = symtable.symtable(path.read_text(encoding="utf-8", errors="replace"), str(path), "exec")
        held[module] = {s.get_name() for s in table.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}
    return held


def is_test(node: ast.AST) -> bool:
    return (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test")) or \
        (isinstance(node, ast.ClassDef) and node.name.startswith("Test"))


def defined(node: ast.AST) -> set[str]:
    """Each name that a statement of a module's top level binds."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return {node.name}
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return {(a.asname or a.name).split(".")[0] for a in node.names}
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}


def used(node: ast.AST) -> set[str]:
    """Each name that a statement reads, and each parameter name, because a parameter of a test names a fixture."""
    names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    names |= {a.arg for n in ast.walk(node) if isinstance(n, ast.arguments) for a in [*n.posonlyargs, *n.args, *n.kwonlyargs]}
    return names


def import_kind(node: ast.Import | ast.ImportFrom, moved: set[str]) -> tuple[str, list[ast.alias]]:
    """`neutral`, `moved`, `mixed` or `legacy` for one import statement, with the names that are moved modules."""
    if isinstance(node, ast.ImportFrom):
        module = node.module or ""
        if node.level:
            return "legacy", []
        if module == PKG:
            names = [a for a in node.names if a.name in moved]
            return ("moved" if len(names) == len(node.names) else "mixed" if names else "legacy"), names
        if module.startswith(PKG + "."):
            return ("moved" if module.count(".") == 2 and module.split(".")[2] in moved else "legacy"), list(node.names)
        top = module.split(".")[0]
        # A helper module of the engine's tests is the engine's, so a test that imports it can move.
        if top in LEGACY_TOPS or (top == "tests" and module not in ALLOWED_TEST_HELPERS and not module.startswith(ENGINE_TEST_HELPERS)):
            return "legacy", []
        return "neutral", []
    tops = [a.name for a in node.names]
    if any(t == PKG or t.startswith(PKG + ".") for t in tops):
        ok = all(t.startswith(PKG + ".") and t.count(".") == 2 and t.split(".")[2] in moved for t in tops)
        return ("moved" if ok else "legacy"), list(node.names)
    if any(t.split(".")[0] in (*LEGACY_TOPS, "tests") for t in tops):
        return "legacy", []
    return "neutral", []


def _parametrized(node: ast.AST, name: str) -> bool:
    return any("parametrize" in ast.unparse(d) and re.search(rf"\b{re.escape(name)}\b", ast.unparse(d)) for d in node.decorator_list)


def own_reason(node: ast.AST, fixtures: set[str], moved: set[str]) -> str:
    """Why a statement cannot move by what it holds itself, or an empty text."""
    for inner in ast.walk(node):
        if inner is not node and isinstance(inner, (ast.Import, ast.ImportFrom)) and import_kind(inner, moved)[0] in ("legacy", "mixed"):
            return f"an import of legacy code inside it, line {inner.lineno}"
        if isinstance(inner, ast.Constant) and isinstance(inner.value, str):
            if inner.value in PATH_PARTS:
                return f"a path part of the legacy tree, line {inner.lineno}"
            if "custom_components" in inner.value or "padspan_ha/" in inner.value:
                rest = DOTTED.sub(lambda m: "" if m.group(1) in moved else "!", inner.value)
                if "!" in rest or "custom_components" in rest or "padspan_ha/" in rest:
                    return f"a text that names a legacy module or path, line {inner.lineno}"
        if isinstance(inner, ast.Name) and inner.id == "__file__":
            return f"__file__, line {inner.lineno}"
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
        for a in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]:
            if a.arg not in fixtures and a.arg not in BUILTIN_FIXTURES and not _parametrized(node, a.arg):
                return f"the fixture {a.arg}, which its file does not define"
    return ""


# The attribute that held the Home Assistant object, and its name in a moved module (hass_to_engine.py).
ENGINE_ATTRIBUTES = {"hass": "engine", "_hass": "_engine"}


def engine_attribute(text: str) -> str:
    """A moved test's text with each attribute `.hass` as `.engine`, and each `._hass` as `._engine`.

    A moved module keeps the object that stood for Home Assistant under the name `engine`
    (tools/conversion/hass_to_engine.py). A legacy test that makes a store with `__new__` sets that object as
    `store.hass`. With the old name the engine's code finds no object, and a rule that falls back to a default would
    pass its test for the wrong reason. A local name `hass` of the test stays: only an attribute changes.

    A test also makes a stand-in for an object of the moved code with `SimpleNamespace(hass=...)`. That keyword is
    the attribute's name, so it changes too. A keyword of another call stays, because it can be a parameter of the
    test's own function.
    """
    if not text:
        return text
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError):
        return text
    lines = text.splitlines(keepends=True)
    places: dict[int, list[tuple[int, str]]] = {}
    callees: list[str] = []                 # for each open bracket, the name that stands directly before it
    for index, tok in enumerate(tokens):
        before = tokens[index - 1] if index else None
        after = tokens[index + 1] if index + 1 < len(tokens) else None
        if tok.type == tokenize.OP and tok.string in "([{":
            callees.append(before.string if tok.string == "(" and before is not None and before.type == tokenize.NAME else "")
        elif tok.type == tokenize.OP and tok.string in ")]}":
            if callees:
                callees.pop()
        if tok.type != tokenize.NAME or tok.string not in ENGINE_ATTRIBUTES:
            continue
        attribute = before is not None and before.type == tokenize.OP and before.string == "."
        keyword = (bool(callees) and callees[-1] == "SimpleNamespace" and after is not None and after.type == tokenize.OP
                   and after.string == "=")
        if attribute or keyword:
            places.setdefault(tok.start[0], []).append((tok.start[1], tok.string))
    for number, columns in places.items():
        line = lines[number - 1]
        for column, old in sorted(columns, reverse=True):
            line = line[:column] + ENGINE_ATTRIBUTES[old] + line[column + len(old):]
        lines[number - 1] = line
    return "".join(lines)


def _lacking(node: ast.AST, aliases: dict[str, str], held: dict[str, set[str]]) -> str:
    """The first name that a statement reads from a moved module whose engine file does not hold the name.

    The statement can import the module, or a name of it, inside its own body. A test function often does, and such
    an import counts as one at the file's top does.
    """
    aliases = dict(aliases)
    for inner in ast.walk(node):
        if isinstance(inner, ast.ImportFrom) and not inner.level:
            module = inner.module or ""
            if module == PKG:
                aliases.update({a.asname or a.name: a.name for a in inner.names if a.name in held})
            elif module.startswith(PKG + ".") and module.count(".") == 2 and module.split(".")[2] in held:
                own = module.split(".")[2]
                for a in inner.names:
                    if a.name not in held[own]:
                        return f"{a.name}, which the engine's {own}.py does not hold"
        elif isinstance(inner, ast.Import):
            aliases.update({a.asname: a.name.split(".")[2] for a in inner.names
                            if a.asname and a.name.startswith(PKG + ".") and a.name.count(".") == 2 and a.name.split(".")[2] in held})
    for inner in ast.walk(node):
        if isinstance(inner, ast.Attribute) and isinstance(inner.value, ast.Name) and inner.value.id in aliases:
            module = aliases[inner.value.id]
            if inner.attr not in held.get(module, {inner.attr}):
                return f"{inner.value.id}.{inner.attr}, which the engine's {module}.py does not hold"
    return ""


def split(text: str, name: str, moved: set[str], keep_here: set[str] = frozenset(), held: dict[str, set[str]] | None = None) -> Split:
    """The two halves of one test file's text."""
    body = ast.parse(text).body
    lines = text.splitlines(keepends=True)
    starts = [min([n.lineno, *[d.lineno for d in getattr(n, "decorator_list", [])]]) for n in body]
    chunks, end = [], 0
    for node in body:                       # a chunk holds the lines after the statement before, to this statement's end
        chunks.append((end, node.end_lineno))
        end = node.end_lineno
    tail = "".join(lines[end:])
    fixtures = {n.name for n in body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    kinds: dict[int, tuple[str, list[ast.alias]]] = {}
    legacy_names: set[str] = set()
    aliases: dict[str, str] = {}            # a local name of a moved module, and the module
    for i, node in enumerate(body):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            kinds[i] = import_kind(node, moved)
            module = (node.module or "") if isinstance(node, ast.ImportFrom) else ""
            if held is not None and kinds[i][0] == "moved" and module.startswith(PKG + "."):
                # A name that the engine's file of a moved module does not hold stays legacy: the bridge keeps it.
                have = [a for a in node.names if a.name in held.get(module.split(".")[2], {a.name})]
                if len(have) < len(node.names):
                    kinds[i] = ("mixed" if have else "legacy", have)
            if kinds[i][0] == "legacy":
                legacy_names |= defined(node)
            elif kinds[i][0] == "mixed":
                legacy_names |= {a.asname or a.name for a in node.names if a not in kinds[i][1]}
            if held is not None and kinds[i][0] in ("moved", "mixed"):
                if isinstance(node, ast.ImportFrom) and module == PKG:
                    aliases.update({a.asname or a.name: a.name for a in kinds[i][1]})
                elif isinstance(node, ast.Import):
                    aliases.update({a.asname: a.name.split(".")[2] for a in node.names if a.asname})
    reason: dict[int, str] = {}
    for i, node in enumerate(body):
        if i in kinds:
            continue
        why = own_reason(node, fixtures, moved)
        hit = used(node) & legacy_names
        if not why and hit:
            why = f"it uses {sorted(hit)[0]} of legacy code"
        if not why and held is not None and _lacking(node, aliases, held):
            why = f"it uses {_lacking(node, aliases, held)}"
        if not why and is_test(node) and f"{name}::{node.name}" in keep_here:
            why = keep_here[f"{name}::{node.name}"] if isinstance(keep_here, dict) else "kept by the option --keep"
        if why:
            reason[i] = why
    # An autouse fixture runs for each test of its file, and no test names it. So it goes with the moved tests, and a
    # test stays when one of them stays.
    autouse = {i for i, n in enumerate(body) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
               and any("autouse=True" in ast.unparse(d) for d in n.decorator_list)}
    changed = True
    while changed:
        changed = False
        staying_names = set().union(*[defined(body[i]) for i in reason]) if reason else set()
        stuck = sorted(body[i].name for i in autouse if i in reason)
        for i, node in enumerate(body):
            hit = used(node) & staying_names
            if i not in kinds and i not in reason and hit:
                reason[i] = f"it uses {sorted(hit)[0]}, which stays"
                changed = True
            elif i not in reason and stuck and is_test(node):
                reason[i] = f"the autouse fixture {stuck[0]} of its file, which stays"
                changed = True
    tests = [i for i, n in enumerate(body) if is_test(n)]
    moving = [i for i in tests if i not in reason]
    keep = set(moving)
    grew = bool(keep)
    while grew:                             # each clean statement that binds a name that a kept statement uses
        grew = False
        need = set().union(*[used(body[i]) for i in keep])
        for i, node in enumerate(body):
            if i in keep or i in reason or is_test(node) or (i in kinds and kinds[i][0] == "legacy"):
                continue
            names = {a.asname or a.name for a in kinds[i][1]} if i in kinds and kinds[i][0] == "mixed" else defined(node)
            future = isinstance(node, ast.ImportFrom) and node.module == "__future__"
            docstring = i == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
            if future or docstring or "pytestmark" in names or names & need or i in autouse:
                keep.add(i)
                grew = True
    pieces = []
    for i in sorted(keep):
        first, last = chunks[i]
        piece = "".join(lines[first:last])
        if i in kinds and kinds[i][0] == "mixed":
            only_moved = ast.ImportFrom(module=body[i].module, names=kinds[i][1], level=0)
            piece = "".join(lines[first:starts[i] - 1]) + ast.unparse(only_moved) + "\n"
        pieces.append(piece)
    engine_text = engine_attribute(PACKAGE_NAME.sub(ENGINE, "".join(pieces)))
    if engine_text and not engine_text.endswith("\n"):
        engine_text += "\n"
    legacy_text = "".join("".join(lines[chunks[i][0]:chunks[i][1]]) for i in range(len(body)) if i not in moving) + tail
    return Split([body[i].name for i in moving], [(body[i].name, reason[i]) for i in tests if i in reason], engine_text, legacy_text)


def names_moved_module(text: str, moved: set[str]) -> bool:
    """True when a test file names a moved module other than `const`."""
    named = {m for m in DOTTED.findall(text) if m}
    for match in re.finditer(r"from custom_components\.padspan_ha import ([^\n(]+|\([^)]*\))", text):
        named |= set(re.findall(r"[a-z_0-9]+", re.sub(r"\bas\s+\w+", "", match.group(1))))
    return bool(named & (moved - {"const"}))


def kept_tests(root: Path) -> dict[str, str]:
    """Each test that the table tests-kept.json keeps in its legacy file, as FILE::TEST, with the reason to print."""
    path = root / KEPT_TABLE
    if not path.is_file():
        return {}
    rows = json.loads(path.read_text(encoding="utf-8"))["kept"]
    return {row["test"]: f"kept by {path.name}: {row['why']}" for row in rows}


def target_for(engine_tests: Path, name: str) -> Path:
    """The file of tests/engine/ for the moved tests of a split file: its own name, or the first free `_partN` name."""
    path, n = engine_tests / name, 2
    while path.exists():
        path = engine_tests / f"{Path(name).stem}_part{n}.py"
        n += 1
    return path


def main(argv: list[str], root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="move the tests")
    parser.add_argument("--keep", action="append", default=[], metavar="FILE::TEST", help="leave that test in its legacy file")
    parser.add_argument("--why", nargs="+", metavar="FILE", help="print why each test of those files stays")
    args = parser.parse_args(argv)
    moved = moved_modules(root)
    held = held_names(root, moved)
    keep ={**dict.fromkeys(args.keep, "kept by the option --keep"), **kept_tests(root)}
    tests, engine_tests = root / "tests", root / "tests" / "engine"
    whole = parts = unchanged = moving = staying = 0
    for path in sorted(tests.glob("test_*.py")):
        if args.why and path.name not in args.why:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if not names_moved_module(text, moved):
            continue
        try:
            result = split(text, path.name, moved, keep, held)
        except SyntaxError as err:
            print(f"SKIPPED {path.name}: {err}")
            continue
        staying += len(result.staying)
        if not result.moving:
            unchanged += 1
            if not args.why:
                continue
        moving += len(result.moving)
        all_move = bool(result.moving) and not result.staying
        whole += all_move
        parts += bool(result.moving) and not all_move
        print(f"{'WHOLE' if all_move else 'SPLIT' if result.moving else 'STAYS'} {path.name}: {len(result.moving)} move, {len(result.staying)} stay")
        if args.why:
            for test, why in result.staying:
                print(f"      {test} stays: {why}")
        if not args.apply or not result.moving:
            continue
        target = target_for(engine_tests, path.name)
        if all_move:
            subprocess.run(["git", "-C", str(root), "mv", f"tests/{path.name}", target.relative_to(root).as_posix()], check=True)
        else:
            path.write_text(result.legacy_text, encoding="utf-8", newline="\n")
        target.write_text(result.engine_text, encoding="utf-8", newline="\n")
    print(f"{'moved' if args.apply else 'would move'}: {moving} tests, from {whole} files that move whole and {parts} files that split. "
          f"{staying} tests stay in those files and in {unchanged} files that give no test")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
