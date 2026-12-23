#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The closure check: which modules of the integration can move into the engine (CONVERSION_PLAN.md, section 12).

    python tools/conversion/closure.py --out FILE     write the table as JSON
    python tools/conversion/closure.py --check FILE   change nothing; exit 1 if the file is out of date

A module moves when it imports no `homeassistant` module, directly or through
a module of the integration that it imports, and takes no `hass` object. The
table gives each module one of four classes:

    pure         no Home Assistant import in its closure, and no `hass` object
    hass_object  no Home Assistant import in its closure, and a `hass` parameter or a read of `hass.data`
    type_only    the closure's only Home Assistant imports sit under `if TYPE_CHECKING:`
    bound        a Home Assistant import at run time, in the module or in its closure

For a `bound` module the table names the first chain of imports that reaches
Home Assistant. It never imports the integration: it reads the source with ast.

The table describes the legacy build, so the tool reads the integration from
the worktree of the starting commit (tools/conversion/legacy.py).
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HA = "homeassistant"


def legacy_package() -> Path:
    """The integration's folder in the worktree of the starting commit."""
    spec = importlib.util.spec_from_file_location("conversion_legacy", ROOT / "tools" / "conversion" / "legacy.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.root() / "custom_components" / "padspan_ha"


def module_name(path: Path, package: Path) -> str:
    """The dotted name of a file inside the package, with `__init__` for a package's own file."""
    return ".".join(path.relative_to(package).with_suffix("").parts)


def _type_checking_lines(tree: ast.AST) -> set[int]:
    """The line of each node inside an `if TYPE_CHECKING:` block."""
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If):
            test = node.test
            name = test.id if isinstance(test, ast.Name) else test.attr if isinstance(test, ast.Attribute) else ""
            if name == "TYPE_CHECKING":
                for child in node.body:
                    for inner in ast.walk(child):
                        if hasattr(inner, "lineno"):
                            lines.add(inner.lineno)
    return lines


def _base(current: str, level: int) -> str:
    """The dotted name of the package that the dots of a relative import name, seen from the module `current`."""
    parts = current.split(".")[:-1]
    if level > 1:
        parts = parts[: len(parts) - (level - 1)]
    return ".".join(parts)


def _target(stem: str, known: set[str]) -> str | None:
    """The file that a dotted name runs: the module's file, or else the package's own `__init__`."""
    if stem and stem in known:
        return stem
    init = f"{stem}.__init__" if stem else "__init__"
    return init if init in known else None


def read_module(path: Path, name: str, known: set[str]) -> dict:
    """What one module imports, and whether it takes a `hass` object."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    typed = _type_checking_lines(tree)
    info = {"ha_runtime": [], "ha_type_only": [], "local": [], "third_party": [], "hass_object": []}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top == HA:
                    info["ha_type_only" if node.lineno in typed else "ha_runtime"].append(alias.name)
                elif top not in sys.stdlib_module_names:
                    info["third_party"].append(top)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                top = (node.module or "").split(".")[0]
                if top == HA:
                    info["ha_type_only" if node.lineno in typed else "ha_runtime"].append(node.module)
                elif top and top not in sys.stdlib_module_names:
                    info["third_party"].append(top)
                continue
            # `from .x import y` runs x, and y too when y is a module of x. `from . import y` runs y when y is
            # a module, and the package's own `__init__` when y is a name that `__init__` defines.
            base = _base(name, node.level)
            owner = ".".join(p for p in (base, node.module) if p)
            found = [_target(owner, known)] if node.module else []
            for alias in node.names:
                sub = f"{owner}.{alias.name}" if owner else alias.name
                found.append(_target(sub, known) if node.module else _target(sub, known) or _target(base, known))
            info["local"] += [m for m in found if m and m != name]
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args
            for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
                if arg.arg == "hass":
                    info["hass_object"].append(f"{node.name}() takes hass, line {node.lineno}")
        elif isinstance(node, ast.Attribute) and node.attr == "data" and isinstance(node.value, ast.Name) and node.value.id == "hass":
            info["hass_object"].append(f"hass.data, line {node.lineno}")
    for key in info:
        info[key] = sorted(set(info[key]))
    return info


def closure_table(package: Path | None = None) -> dict:
    """Each module of the package with its class, and the chain to Home Assistant for a bound one."""
    package = package or legacy_package()
    # The panel's folder holds no module of the integration, and the folder `engine` holds the new engine package,
    # which is the target of the move and no legacy module.
    files = sorted(p for p in package.rglob("*.py")
                   if "__pycache__" not in p.parts and p.relative_to(package).parts[0] not in ("www", "engine"))
    names = {module_name(p, package): p for p in files}
    known = set(names)
    info = {name: read_module(path, name, known) for name, path in names.items()}

    def chain(start: str, runtime: bool) -> list[str] | None:
        """The first chain of local imports from `start` to a module with a Home Assistant import of that kind."""
        key = "ha_runtime" if runtime else "ha_type_only"
        seen, queue = {start}, [[start]]
        while queue:
            path = queue.pop(0)
            if info[path[-1]][key]:
                return path
            for nxt in info[path[-1]]["local"]:
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append([*path, nxt])
        return None

    table = {}
    for name in sorted(names):
        runtime, typed = chain(name, True), chain(name, False)
        if runtime:
            kind, why = "bound", " -> ".join([*runtime, info[runtime[-1]]["ha_runtime"][0]])
        elif typed:
            kind, why = "type_only", " -> ".join([*typed, info[typed[-1]]["ha_type_only"][0]])
        elif info[name]["hass_object"]:
            kind, why = "hass_object", info[name]["hass_object"][0]
        else:
            kind, why = "pure", ""
        table[name] = {"file": names[name].relative_to(package.parents[1]).as_posix(), "class": kind, "why": why,
                       "third_party": info[name]["third_party"], "hass_object": info[name]["hass_object"]}
    counts = {kind: sum(1 for row in table.values() if row["class"] == kind) for kind in ("pure", "hass_object", "type_only", "bound")}
    return {"package": package.relative_to(package.parents[1]).as_posix(), "counts": counts, "modules": table}


def render(table: dict) -> str:
    return json.dumps(table, indent=1, sort_keys=True) + "\n"


def main(argv: list[str], package: Path | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--check", type=Path)
    args = parser.parse_args(argv)
    table = closure_table(package)
    text = render(table)
    counts = ", ".join(f"{n} {kind}" for kind, n in table["counts"].items())
    if args.check:
        if not args.check.exists() or args.check.read_text(encoding="utf-8") != text:
            print(f"FAIL: {args.check} is out of date. Run: python tools/conversion/closure.py --out {args.check}")
            return 1
        print(f"PASS: {args.check} is current: {len(table['modules'])} modules, {counts}")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {args.out}: {len(table['modules'])} modules, {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
