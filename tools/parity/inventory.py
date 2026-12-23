#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The parity inventories: what the integration and its panel hold, read from the source.

    python tools/parity/inventory.py --out <folder>    write inventories.json and inventories.md
    python tools/parity/inventory.py --check <folder>  change nothing; exit 1 if the files are out of date

It never imports the integration, so it runs without Home Assistant. The
entities, services, events, settings, menu, tabs and websocket commands come
from scripts/build_manual_reference.py, which the manual's tables already use.
This file adds what that script does not read: who calls each command, the
stored keys, each config.path use, the HTTP views and static paths, the panels,
the browser storage keys, the view addresses, the modules that reach the
network, and the test files that name each command, setting and stored key.

The inventories describe the legacy build, so the tool reads each file from the
worktree of the starting commit (tools/conversion/legacy.py), never from the
working tree of `main`.
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
THIS_TOOL = "tools/parity/inventory.py"
_LEGACY: list[Path] = []
SKIP_JS = ("vendor", "lib")
NETWORK_IMPORTS = ("aiohttp", "requests", "httpx", "urllib.request", "socket", "websockets", "http.client")
NETWORK_CALLS = ("async_get_clientsession", "async_create_clientsession")
STORE_KEY = re.compile(r"^padspan_ha\.[a-z0-9_.]+$")
STORE_CALLS = ("Store", "SafeStore")
STORAGE_CALL = re.compile(r"\b(localStorage|sessionStorage)\.(?:getItem|setItem|removeItem)\(\s*(['\"`])([^'\"`$]+)\2")
VIEW_ADDRESS = re.compile(r"[?&]view=([a-z0-9_\-]+)")
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
STORAGE_NAME = re.compile(r"\b(localStorage|sessionStorage)\.(?:getItem|setItem|removeItem)\(\s*([A-Za-z_$][\w$]*)\s*[,)]")
# One name of a const declaration with its string value. A declaration can hold several names, as in
# const ID_KEY = "a", NAME_KEY = "b"; so a name follows the word const or a comma, and a comma or a semicolon ends it.
JS_CONSTANT = re.compile(r"(?:\bconst\s+|,\s*)([A-Za-z_$][\w$]*)\s*=\s*(['\"])([^'\"\n]+)\2(?=\s*[,;])")
CAPITALS = re.compile(r"^_*[A-Z][A-Z0-9_]*$")
STORAGE_KEY_VALUE = re.compile(r"^padspan[a-z0-9_]*$")


def legacy_root() -> Path:
    """The worktree of the starting commit, found once for each run."""
    if not _LEGACY:
        spec = importlib.util.spec_from_file_location("conversion_legacy", ROOT / "tools" / "conversion" / "legacy.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _LEGACY.append(module.root())
    return _LEGACY[0]


def package() -> Path:
    return legacy_root() / "custom_components" / "padspan_ha"


def manual_reference():
    """The legacy build's scripts/build_manual_reference.py as a module. It reads the tree that holds it."""
    spec = importlib.util.spec_from_file_location("build_manual_reference", legacy_root() / "scripts" / "build_manual_reference.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def rel(path: Path) -> str:
    return path.relative_to(legacy_root()).as_posix()


def python_sources() -> dict[str, str]:
    return {rel(p): p.read_text(encoding="utf-8") for p in sorted(package().glob("*.py"))}


def js_sources() -> dict[str, str]:
    out = {}
    www = package() / "www" / "padspan-ha"
    for p in sorted(www.rglob("*.js")):
        if not any(part in SKIP_JS for part in p.relative_to(www).parts):
            out[rel(p)] = p.read_text(encoding="utf-8", errors="replace")
    return out


def other_sources() -> dict[str, str]:
    """The tests and the tools, which also name commands, settings and stored keys."""
    out = {}
    for folder, patterns in (("tests", ("*.py", "*.mjs")), ("tests_ha", ("*.py",)), ("tools", ("*.py", "*.js")),
                             ("scripts", ("*.py",))):
        for pattern in patterns:
            for p in sorted((legacy_root() / folder).rglob(pattern)):
                if rel(p) != THIS_TOOL:
                    out[rel(p)] = p.read_text(encoding="utf-8", errors="replace")
    return out


def files_naming(tokens: list[str], sources: dict[str, str], whole_word: bool) -> dict[str, list[str]]:
    """For each token, the files whose text holds it. One pass over each file."""
    if not tokens:
        return {}
    found: dict[str, set[str]] = defaultdict(set)
    if whole_word:
        # Each token is an identifier, so one split of a file into identifiers answers for all tokens.
        wanted = set(tokens)
        for name, text in sources.items():
            for token in wanted.intersection(IDENTIFIER.findall(text)):
                found[token].add(name)
    else:
        pattern = re.compile("|".join(re.escape(t) for t in sorted(tokens, key=len, reverse=True)))
        for name, text in sources.items():
            for token in set(pattern.findall(text)):
                found[token].add(name)
    return {t: sorted(found.get(t, ())) for t in tokens}


def callers(types: list[str], sources: dict[str, str]) -> dict[str, list[str]]:
    """For each command type, the files that name it, with its padspan_ha/ prefix or without.

    The panel's views send most commands through a helper that adds the prefix, as in
    call("cleanup_get", {}), so the full type alone misses them. The bare name counts
    only as a whole identifier. A short bare name can also match an unrelated identifier,
    so a row with a caller is a lead, and a row with none holds no mention at all.
    """
    bare = {t: t.split("/", 1)[1] for t in types}
    full = files_naming(types, sources, False)
    short = files_naming(sorted(set(bare.values())), sources, True)
    return {t: sorted(set(full[t]) | set(short[bare[t]])) for t in types}


def call_name(node: ast.Call) -> str:
    return node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")


def stored_keys(trees: dict[str, ast.Module]) -> list[dict]:
    """Each padspan_ha.<name> string in the Python source, with the modules that hold it.

    Such a string is a store's key only when a Store call holds it, as a string or through the constant that names it.
    The others are a folder under .storage, a notification title or a key that a helper builds, so each row says which.
    """
    found: dict[str, set[str]] = defaultdict(set)
    named: dict[str, set[str]] = defaultdict(set)    # the constant names that hold each key
    in_call: set[str] = set()                        # the keys and the names that a Store( call holds
    for module, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and STORE_KEY.match(node.value):
                found[node.value].add(module)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Constant) \
                    and isinstance(node.value.value, str) and STORE_KEY.match(node.value.value):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                named[node.value.value].update(t.id for t in targets if isinstance(t, ast.Name))
            elif isinstance(node, ast.Call) and call_name(node) in STORE_CALLS:
                for arg in list(node.args) + [k.value for k in node.keywords]:
                    for part in ast.walk(arg):
                        if isinstance(part, ast.Constant) and isinstance(part.value, str):
                            in_call.add(part.value)
                        elif isinstance(part, ast.Name):
                            in_call.add(part.id)
                        elif isinstance(part, ast.Attribute):
                            in_call.add(part.attr)
    return [{"key": k, "modules": sorted(v), "in_store_call": k in in_call or bool(named[k] & in_call)}
            for k, v in sorted(found.items())]


def calls_matching(trees: dict[str, ast.Module], test) -> list[dict]:
    out = []
    for module, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and test(node):
                out.append({"module": module, "line": node.lineno, "call": ast.unparse(node)[:200]})
    return out


def is_config_path(node: ast.Call) -> bool:
    f = node.func
    return isinstance(f, ast.Attribute) and f.attr == "path" and isinstance(f.value, ast.Attribute) and f.value.attr == "config"


def is_static_path(node: ast.Call) -> bool:
    """A call that serves a folder: Home Assistant's own functions, and the integration's helper _register_static."""
    name = call_name(node)
    return "register" in name and "static" in name


def http_views(trees: dict[str, ast.Module]) -> list[dict]:
    """Each class with a url attribute, which is how a Home Assistant HTTP view names its route."""
    out = []
    for module, tree in trees.items():
        for cls in ast.walk(tree):
            if not isinstance(cls, ast.ClassDef):
                continue
            attrs = {t.id: ast.unparse(s.value) for s in cls.body if isinstance(s, ast.Assign)
                     for t in s.targets if isinstance(t, ast.Name)}
            if "url" in attrs:
                out.append({"module": module, "class": cls.name, "url": attrs["url"],
                            "extra_urls": attrs.get("extra_urls", ""), "requires_auth": attrs.get("requires_auth", "")})
    return sorted(out, key=lambda v: (v["module"], v["class"]))


def network_modules(trees: dict[str, ast.Module]) -> list[dict]:
    out = []
    for module, tree in trees.items():
        why: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                why.update(a.name for a in node.names if a.name.startswith(NETWORK_IMPORTS))
            elif isinstance(node, ast.ImportFrom) and node.module and node.module.startswith(NETWORK_IMPORTS):
                why.add(node.module)
            elif isinstance(node, ast.Call) and call_name(node) in NETWORK_CALLS:
                why.add(call_name(node))
        if why:
            out.append({"module": module, "through": sorted(why)})
    return out


def _js_constants(js: dict[str, str]) -> dict[str, dict[str, str]]:
    """For each file, its constants in capitals that hold a string."""
    return {name: {n: v for n, _q, v in JS_CONSTANT.findall(text) if CAPITALS.match(n)} for name, text in js.items()}


def storage_key_constants(js: dict[str, str]) -> list[dict]:
    """Each constant that looks like a storage key, in a file that uses browser storage, and that no storage call names.

    A helper such as _store(key, value) hides its key from the call, so the key shows only as the constant
    that a caller passes. Each row is a lead for a reader, who opens the file.
    """
    known = {(b["key"]) for b in browser_storage(js)}
    out = []
    for name, per_file in _js_constants(js).items():
        if "localStorage" not in js[name] and "sessionStorage" not in js[name]:
            continue
        for const, value in per_file.items():
            if STORAGE_KEY_VALUE.match(value) and value not in known:
                out.append({"name": const, "value": value, "file": name})
    return sorted(out, key=lambda c: (c["file"], c["name"]))


def _storage_uses(js: dict[str, str]):
    """Each use of browser storage: the storage, the key or None, the name that holds an unresolved key, the file.

    A key is a string at the call, or a name whose constant the same file or exactly one other file declares.
    Only a name in capitals counts as a constant: a lower-case name at the call is often a helper's parameter.
    """
    constants = _js_constants(js)
    values: dict[str, set[str]] = defaultdict(set)
    for per_file in constants.values():
        for const, value in per_file.items():
            values[const].add(value)
    for name, text in js.items():
        for storage, _quote, key in STORAGE_CALL.findall(text):
            yield storage, key, None, name
        for storage, const in STORAGE_NAME.findall(text):
            if const in constants[name]:
                yield storage, constants[name][const], None, name
            elif len(values.get(const, ())) == 1:
                yield storage, next(iter(values[const])), None, name
            else:
                yield storage, None, const, name


def browser_storage(js: dict[str, str]) -> list[dict]:
    found: dict[tuple[str, str], set[str]] = defaultdict(set)
    for storage, key, _const, name in _storage_uses(js):
        if key is not None:
            found[(storage, key)].add(name)
    return [{"storage": s, "key": k, "files": sorted(v)} for (s, k), v in sorted(found.items())]


def browser_storage_unresolved(js: dict[str, str]) -> list[dict]:
    """Each storage use whose key is a name that no constant settles, so a reader must open the file."""
    found: dict[tuple[str, str], set[str]] = defaultdict(set)
    for storage, key, const, name in _storage_uses(js):
        if key is None:
            found[(storage, const)].add(name)
    return [{"storage": s, "name": c, "files": sorted(v)} for (s, c), v in sorted(found.items())]


def view_addresses(js: dict[str, str]) -> list[dict]:
    found: dict[str, set[str]] = defaultdict(set)
    for name, text in js.items():
        for view in VIEW_ADDRESS.findall(text):
            found[view].add(name)
    return [{"view": k, "files": sorted(v)} for k, v in sorted(found.items())]


def build() -> dict:
    ref = manual_reference()
    py_text, js, other = python_sources(), js_sources(), other_sources()
    trees = {name: ast.parse(text) for name, text in py_text.items()}
    tests = {n: t for n, t in other.items() if n.startswith(("tests/", "tests_ha/"))}
    tools = {n: t for n, t in other.items() if n.startswith(("tools/", "scripts/"))}

    commands = ref.ws_commands_in_code()
    types = [c["type"] for c in commands]
    by_panel, by_test, by_tool = (callers(types, src) for src in (js, tests, tools))
    for c in commands:
        c["panel_files"], c["test_files"], c["tool_files"] = by_panel[c["type"]], by_test[c["type"]], by_tool[c["type"]]

    # A setting is a key of DEFAULT_SETTINGS, or a key that the save command's schema accepts with no default.
    defaults, ranges, schema = ref.default_settings(), ref.setting_ranges(), set(ref.schema_keys())
    keys = sorted(ref.setting_keys())
    in_py, in_js, in_tests = (files_naming(keys, src, True) for src in (py_text, js, tests))
    settings = [{"key": k, "has_default": k in defaults, "default": defaults.get(k), "in_schema": k in schema,
                 "range": ranges.get(k, ""), "python_files": in_py[k], "panel_files": in_js[k], "test_files": in_tests[k]}
                for k in keys]

    stores = stored_keys(trees)
    store_tests = files_naming([s["key"] for s in stores], tests, False)
    for s in stores:
        s["test_files"] = store_tests[s["key"]]

    events = ref.events_in_code()
    menu = ref.menu_in_code()
    return {
        "commands": commands,
        "settings": settings,
        "stored_keys": stores,
        "store_calls": calls_matching(trees, lambda n: call_name(n) == "Store"),
        "config_paths": calls_matching(trees, is_config_path),
        "entities": sorted([list(e) for e in ref.entity_classes_in_code()]),
        "services": sorted(ref.registered_services()),
        "events": {name: sorted(data) if isinstance(data, (set, list, tuple)) else data for name, data in sorted(events.items())},
        "menu": menu,
        "screen_tabs": ref.screen_tabs_in_code(),
        "http_views": http_views(trees),
        "http_registrations": calls_matching(trees, lambda n: call_name(n) == "register_view" or "webhook" in ast.unparse(n.func)),
        "static_paths": calls_matching(trees, is_static_path),
        "panels": calls_matching(trees, lambda n: "register" in call_name(n) and "panel" in call_name(n)),
        "browser_storage": browser_storage(js),
        "browser_storage_unresolved": browser_storage_unresolved(js),
        "storage_key_constants": storage_key_constants(js),
        "view_addresses": view_addresses(js),
        "network_modules": network_modules(trees),
    }


def markdown(inv: dict) -> str:
    cmds = inv["commands"]
    unused = [c for c in cmds if not c["panel_files"]]
    lines = ["# Parity inventories", "", "Made by `tools/parity/inventory.py` from the source. `inventories.json` holds each row whole.", "",
             "| Inventory | Count |", "|---|---|"]
    for name in ("commands", "settings", "stored_keys", "store_calls", "config_paths", "entities", "services", "events",
                 "http_views", "http_registrations", "static_paths", "panels", "browser_storage", "browser_storage_unresolved", "storage_key_constants", "view_addresses", "network_modules"):
        lines.append(f"| {name} | {len(inv[name])} |")
    lines += ["", "## Commands that no panel file names", "",
              f"{len(unused)} commands out of {len(cmds)}, counted with the `padspan_ha/` prefix and without it. "
              "A caller can still be a test, a tool or a name that the panel builds from parts.", "",
              "| Command | Module | Test files | Tool files |", "|---|---|---|---|"]
    lines += [f"| `{c['type']}` | `{c['module']}` | {len(c['test_files'])} | {len(c['tool_files'])} |" for c in unused]
    quiet = [s for s in inv["settings"] if not s["panel_files"]]
    no_default = [s for s in inv["settings"] if not s["has_default"]]
    no_schema = [s for s in inv["settings"] if not s["in_schema"]]
    lines += ["", "## Settings with no default", "",
              f"{len(no_default)} keys that the save command accepts and that `DEFAULT_SETTINGS` does not hold: "
              + ", ".join(f"`{s['key']}`" for s in no_default) + ".", "",
              "## Settings that the save command does not accept", "",
              f"{len(no_schema)} keys of `DEFAULT_SETTINGS` that are not in the schema of `padspan_ha/settings_set`: "
              + ", ".join(f"`{s['key']}`" for s in no_schema) + "."]
    lines += ["", "## Settings that no panel file names", "", f"{len(quiet)} settings out of {len(inv['settings'])}.", "",
              "| Setting | Default | Python files | Test files |", "|---|---|---|---|"]
    lines += [f"| `{s['key']}` | `{json.dumps(s['default'])}` | {len(s['python_files'])} | {len(s['test_files'])} |" for s in quiet]
    lines += ["", "## Stored keys", "",
              "Each `padspan_ha.<name>` string in the Python source. A key with no Store call names a folder, a title or "
              "another thing, and a reader must open its module.", "",
              "| Key | Modules | A Store call uses it | Test files |", "|---|---|---|---|"]
    lines += [f"| `{s['key']}` | {', '.join('`' + m.rsplit('/', 1)[-1] + '`' for m in s['modules'])} | "
              f"{'yes' if s['in_store_call'] else 'no'} | {len(s['test_files'])} |" for s in inv["stored_keys"]]
    lines += ["", "## HTTP views", "", "| Module | Class | URL | Needs a login |", "|---|---|---|---|"]
    lines += [f"| `{v['module'].rsplit('/', 1)[-1]}` | `{v['class']}` | `{v['url']}` | `{v['requires_auth'] or 'default'}` |" for v in inv["http_views"]]
    lines += ["", "## Browser storage keys", "", "| Storage | Key | Files |", "|---|---|---|"]
    lines += [f"| {b['storage']} | `{b['key']}` | {len(b['files'])} |" for b in inv["browser_storage"]]
    lines += ["", "## Browser storage uses with a key that no constant settles", "",
              "A reader must open each file to find the key.", "", "| Storage | Name at the call | Files |", "|---|---|---|"]
    lines += [f"| {b['storage']} | `{b['name']}` | {', '.join('`' + f.rsplit('/', 1)[-1] + '`' for f in b['files'])} |"
              for b in inv["browser_storage_unresolved"]]
    lines += ["", "## Constants that look like a storage key", "",
              "Each one sits in a file that uses browser storage, and no storage call names it. A helper can pass it on.", "",
              "| Constant | Value | File |", "|---|---|---|"]
    lines += [f"| `{c['name']}` | `{c['value']}` | `{c['file'].rsplit('/', 1)[-1]}` |" for c in inv["storage_key_constants"]]
    lines += ["", "## Modules that reach the network", "", "| Module | Through |", "|---|---|"]
    lines += [f"| `{n['module'].rsplit('/', 1)[-1]}` | {', '.join('`' + t + '`' for t in n['through'])} |" for n in inv["network_modules"]]
    return "\n".join(lines) + "\n"


def outputs(inv: dict) -> dict[str, str]:
    return {"inventories.json": json.dumps(inv, indent=1, sort_keys=True, default=str) + "\n", "inventories.md": markdown(inv)}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--check", type=Path)
    args = parser.parse_args(argv)
    files = outputs(build())
    folder = args.out or args.check
    if args.check:
        stale = [n for n, text in files.items() if not (folder / n).exists() or (folder / n).read_text(encoding="utf-8") != text]
        for name in stale:
            print(f"out of date: {folder / name}")
        return 1 if stale else 0
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {folder / name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
