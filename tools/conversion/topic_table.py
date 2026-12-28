#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The topic table: the topic of each legacy read that becomes live data, and the fields that each role gets.

    python tools/conversion/topic_table.py --out FILE     write the table as JSON
    python tools/conversion/topic_table.py --check FILE   change nothing; exit 1 if the file is out of date

A legacy read with the fate `topic` in tools/conversion/tables/commands.json has
no successor as a command (CONVERSION_PLAN.md, section 6). Its data comes
through a topic of the engine or of the bridge. The table has three sources:

    tables/commands.json        each such read with its side and its access rule
    tables/topics-design.json   written by hand: each topic, what it holds, and the reads that it replaces
    the legacy handlers         the top-level keys of each read's reply, read with ast from the worktree
                                of the starting commit (tools/conversion/legacy.py)

The access rule of a topic follows section 6. When each of its reads has one
rule, the topic has that rule. When they differ, the topic has a stream for
each role, and the member's stream holds only the fields of the reads that a
member may call. A read that needs an administrator only with Enhanced security
gives its fields to the member's stream while that setting is off.

A reply that the tool cannot follow to a dict with constant keys stays in the
table as `open`, with the expression, for the person who writes the handler.

The design can say three more things of a read, each with its reason:

    rules        the rule that the handler applies to its own content, where it is stricter than the command's
                 gate: a handler that any user may call, and that gives a member an empty answer. With
                 `fields`, the rule holds for those fields only
    by_command   the fields that never go into a stream, because a stream holds no data of one user (section 6):
                 a signed link, or the caller's own messages. The client gets them by a command
    by_bridge    the fields of an engine read that a module of the bridge makes, such as the furniture on a robot
                 vacuum's map. No stream of the engine holds them: the bridge serves them on a topic of its own

A topic can also have `from`, with an empty list of reads: it replaces no read,
and its state comes from that read, such as the slim set of the live snapshot.
It takes the side, the fields and the access rule of that read, the table
names the read under `from`, and the read stays counted once, for the topic
that replaces it.

A topic can also have `role_difference`: its two roles get the same fields, and
the content inside a field differs, such as a phone's key that only an
administrator gets. Such a topic has a stream for each role.

`commands_with_a_repeat` in the design names each read that stays a command
although the legacy panel repeats it, with what repeats it and what the rebuild
does, because no screen of the rebuild polls (section 6).
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TABLES = Path(__file__).resolve().with_name("tables")
PREFIX = "padspan_ha/"
DEPTH = 4
ALWAYS, NEVER, ENHANCED = "always", "never", "with Enhanced security"


def legacy_package() -> Path:
    """The integration's folder in the worktree of the starting commit."""
    spec = importlib.util.spec_from_file_location("conversion_legacy", ROOT / "tools" / "conversion" / "legacy.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.root() / "custom_components" / "padspan_ha"


def command_type(func: ast.AST) -> str | None:
    """The command of a handler: the `type` of the schema in its websocket_command decorator."""
    for decorator in getattr(func, "decorator_list", []):
        if isinstance(decorator, ast.Call) and decorator.args and isinstance(decorator.args[0], ast.Dict):
            for key, value in zip(decorator.args[0].keys, decorator.args[0].values):
                name = key.value if isinstance(key, ast.Constant) else \
                    key.args[0].value if isinstance(key, ast.Call) and key.args and isinstance(key.args[0], ast.Constant) else None
                if name == "type" and isinstance(value, ast.Constant) and isinstance(value.value, str):
                    return value.value
    return None


class Replies:
    """Reads the reply of each handler of a package, and follows a call to the function that builds the reply.

    `sources` gives each module's text by its name, with no `.py`.
    """

    def __init__(self, sources: dict[str, str]) -> None:
        self.trees = {name: ast.parse(text) for name, text in sources.items()}
        self.functions: dict[str, dict[str, ast.AST]] = {}
        self.imports: dict[str, dict[str, tuple[str, str | None]]] = {}
        self.methods: dict[str, list[tuple[str, ast.AST]]] = {}
        for module, tree in self.trees.items():
            self.functions[module] = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
            self.imports[module] = {}
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.level == 1:
                    for alias in node.names:
                        target = (node.module, alias.name) if node.module else (alias.name, None)
                        self.imports[module][alias.asname or alias.name] = target
            for cls in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
                for item in cls.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        self.methods.setdefault(item.name, []).append((module, item))

    def handlers(self) -> dict[str, tuple[str, ast.AST]]:
        found = {}
        for module, tree in self.trees.items():
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    kind = command_type(node)
                    if kind:
                        found[kind] = (module, node)
        return found

    def reply(self, module: str, func: ast.AST) -> tuple[list[str], list[str]]:
        """The constant top-level keys of a handler's replies, and each part that the tool could not follow."""
        keys: set[str] = set()
        open_: set[str] = set()
        replies = 0
        for node in ast.walk(func):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "send_result" and len(node.args) >= 2:
                replies += 1
                self._value(node.args[1], module, func, 0, keys, open_)
        if not keys and not open_:
            # A subscription answers with events, and a reply with no value has no field.
            open_.add("the handler sends events, and no reply with a value" if not replies else "each reply holds no key")
        return sorted(keys), sorted(open_)

    def _value(self, expr: ast.AST, module: str, scope: ast.AST, depth: int, keys: set[str], open_: set[str]) -> None:
        if depth > DEPTH and not isinstance(expr, ast.Dict):
            open_.add(ast.unparse(expr)[:90])
        elif isinstance(expr, ast.Dict):
            for key, value in zip(expr.keys, expr.values):
                if key is None:
                    self._value(value, module, scope, depth + 1, keys, open_)
                elif isinstance(key, ast.Constant):
                    keys.add(str(key.value))
                else:
                    open_.add("a key that is no constant: " + ast.unparse(key)[:60])
        elif isinstance(expr, ast.Await):
            self._value(expr.value, module, scope, depth, keys, open_)
        elif isinstance(expr, ast.IfExp):
            self._value(expr.body, module, scope, depth, keys, open_)
            self._value(expr.orelse, module, scope, depth, keys, open_)
        elif isinstance(expr, ast.BoolOp):
            for value in expr.values:
                self._value(value, module, scope, depth, keys, open_)
        elif isinstance(expr, ast.Name):
            self._name(expr.id, module, scope, depth, keys, open_)
        elif isinstance(expr, ast.Call):
            self._call(expr, module, scope, depth, keys, open_)
        else:
            open_.add(ast.unparse(expr)[:90])

    def _name(self, name: str, module: str, scope: ast.AST, depth: int, keys: set[str], open_: set[str]) -> None:
        found = False
        for node in ast.walk(scope):
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
                for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                    if isinstance(target, ast.Name) and target.id == name:
                        found = True
                        self._value(node.value, module, scope, depth + 1, keys, open_)
                    elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) and target.value.id == name \
                            and isinstance(target.slice, ast.Constant):
                        keys.add(str(target.slice.value))
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "update" \
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == name:
                for arg in node.args:
                    self._value(arg, module, scope, depth + 1, keys, open_)
                keys.update(k.arg for k in node.keywords if k.arg)
        if not found:
            open_.add(f"the name {name}, which the function does not assign")

    def _call(self, call: ast.Call, module: str, scope: ast.AST, depth: int, keys: set[str], open_: set[str]) -> None:
        func = call.func
        if isinstance(func, ast.Attribute) and func.attr == "async_add_executor_job" and call.args:
            func = call.args[0]
        target: tuple[str, ast.AST] | None = None
        if isinstance(func, ast.Name):
            if func.id == "dict":
                keys.update(k.arg for k in call.keywords if k.arg)
                for arg in call.args:
                    self._value(arg, module, scope, depth + 1, keys, open_)
                return
            if func.id in self.functions.get(module, {}):
                target = (module, self.functions[module][func.id])
            elif func.id in self.imports.get(module, {}):
                other, name = self.imports[module][func.id]
                if name and name in self.functions.get(other, {}):
                    target = (other, self.functions[other][name])
        elif isinstance(func, ast.Attribute):
            owner = func.value
            if isinstance(owner, ast.Name) and owner.id in self.imports.get(module, {}) and self.imports[module][owner.id][1] is None:
                other = self.imports[module][owner.id][0]
                if func.attr in self.functions.get(other, {}):
                    target = (other, self.functions[other][func.attr])
            if target is None:
                # A method: the one class that has it, or the one such class in a module that this module imports.
                found = self.methods.get(func.attr, [])
                near = [m for m in found if m[0] in {other for other, _name in self.imports.get(module, {}).values()}]
                target = found[0] if len(found) == 1 else near[0] if len(near) == 1 else None
        if target is None:
            open_.add(ast.unparse(call)[:90])
            return
        other, callee = target
        returns = [n for n in _own_nodes(callee) if isinstance(n, ast.Return) and n.value is not None]
        if not returns:
            open_.add(f"{callee.name}() returns no value")
        for node in returns:
            self._value(node.value, other, callee, depth + 1, keys, open_)


def _own_nodes(func: ast.AST):
    """Each node of a function's body, without the bodies of the functions that it defines inside."""
    stack = list(ast.iter_child_nodes(func))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            stack.extend(ast.iter_child_nodes(node))


def build_table(commands: list[dict], design: dict, replies: dict[str, dict]) -> dict:
    """The table, with each fault of the design in `faults`."""
    reads = {row["type"]: row for row in commands if row.get("fate") == "topic"}
    faults: list[str] = []
    seen: dict[str, str] = {}
    topics = {}
    for name, entry in design["topics"].items():
        rows = []
        # A topic with `from` replaces no read. Its state comes from that read, so it takes the read's side and its
        # access rule, and the read stays counted once, for the topic that replaces it.
        source = entry.get("from")
        if source:
            if entry["reads"]:
                faults.append(f"{name}: a topic with from replaces no read, so its list of reads is empty")
            if PREFIX + source in reads:
                rows.append(reads[PREFIX + source])
            else:
                faults.append(f"{name}: from names {source}, which is no read with the fate topic in the command table")
                continue
        for bare in [] if source else entry["reads"]:
            kind = PREFIX + bare
            if kind not in reads:
                faults.append(f"{name}: {bare} is no read with the fate topic in the command table")
                continue
            if kind in seen:
                faults.append(f"{bare} is in the topics {seen[kind]} and {name}")
            seen[kind] = name
            rows.append(reads[kind])
        if not rows:
            faults.append(f"{name}: the topic replaces no read")
            continue
        sides = sorted({row["side"] for row in rows})
        if len(sides) != 1:
            faults.append(f"{name}: its reads belong to two sides, {' and '.join(sides)}")
        own = {row["type"][len(PREFIX):] for row in rows}
        for part in ("rules", "by_command", "by_bridge"):
            for bare, item in entry.get(part, {}).items():
                if bare not in own:
                    faults.append(f"{name}: {part} names {bare}, which is no read of the topic")
                if not item.get("why"):
                    faults.append(f"{name}: {part} for {bare} gives no reason")
        # The access rule of a read: the rule of its command, or the rule that its handler applies to its own content.
        # A rule of the design with `fields` holds for those fields only.
        own_rules = entry.get("rules", {})
        access = {row["type"]: row["admin"] if own_rules.get(row["type"][len(PREFIX):], {}).get("fields")
                  else own_rules.get(row["type"][len(PREFIX):], {}).get("access", row["admin"]) for row in rows}

        def field_access(row: dict, field: str) -> str:
            rule = own_rules.get(row["type"][len(PREFIX):])
            return rule.get("access", row["admin"]) if rule and field in rule.get("fields", [field]) else row["admin"]

        if entry.get("by_bridge") and sides != ["engine"]:
            faults.append(f"{name}: by_bridge is for a topic of the engine")
        fields = {}
        # The fields of each read that no stream of the topic holds, by the part of the design that names them.
        apart: dict[str, dict] = {"by_command": {}, "by_bridge": {}}
        for row in rows:
            reply = replies.get(row["type"], {"fields": [], "open": ["no handler found"]})
            out: list[str] = []
            for part, kept in apart.items():
                held = entry.get(part, {}).get(row["type"][len(PREFIX):])
                if not held:
                    continue
                for field in held["fields"]:
                    if field not in reply["fields"] and not reply["open"]:
                        faults.append(f"{name}: {part} names the field {field}, which the reply of {row['type'][len(PREFIX):]} lacks")
                    if field in out:
                        faults.append(f"{name}: the field {field} of {row['type'][len(PREFIX):]} is in by_command and in by_bridge")
                kept[row["type"]] = {"fields": sorted(held["fields"]), "why": held.get("why", "")}
                out += held["fields"]
            fields[row["type"]] = {"fields": [f for f in reply["fields"] if f not in out], "open": reply["open"]}
            for field in own_rules.get(row["type"][len(PREFIX):], {}).get("fields", []):
                if field not in reply["fields"] and not reply["open"]:
                    faults.append(f"{name}: rules names the field {field}, which the reply of {row['type'][len(PREFIX):]} lacks")
        rules = {field_access(row, f) for row in rows for f in fields[row["type"]]["fields"]} | \
            {access[row["type"]] for row in rows if not fields[row["type"]]["fields"]}
        if rules - {ALWAYS, NEVER, ENHANCED}:
            faults.append(f"{name}: an access rule that the table does not know, {sorted(rules - {ALWAYS, NEVER, ENHANCED})}")

        def of(wanted: set[str]) -> list[str]:
            return sorted({f for row in rows for f in fields[row["type"]]["fields"] if field_access(row, f) in wanted})

        topic = {"side": sides[0], "holds": entry["holds"]}
        if entry.get("parameter"):
            topic["parameter"] = entry["parameter"]
        if rules == {NEVER}:
            topic["access"] = "each role"
            topic["streams"] = {"each role": of({NEVER})}
        elif rules == {ALWAYS}:
            topic["access"] = "administrator only"
            topic["streams"] = {"administrator": of({ALWAYS})}
        else:
            topic["access"] = "a stream for each role"
            topic["streams"] = {"administrator": of({ALWAYS, NEVER, ENHANCED}), "member": of({NEVER})}
            if ENHANCED in rules:
                topic["streams"]["member while Enhanced security is off"] = of({NEVER, ENHANCED})
        if entry.get("role_difference"):
            # The same fields for both roles, with content that differs inside a field.
            topic["access"] = "a stream for each role"
            every = of({ALWAYS, NEVER, ENHANCED})
            topic["streams"] = {"administrator": every, "member": of({NEVER}) if rules != {NEVER} else every}
            topic["role_difference"] = entry["role_difference"]
        topic["reads"] = {}
        if source:
            topic["from"] = {}
        for row in rows:
            kind, bare = row["type"], row["type"][len(PREFIX):]
            read = {"access": access[kind], "module": row["module"], "fields": fields[kind]["fields"]}
            rule = own_rules.get(bare)
            if rule and rule.get("fields"):
                read["field_access"] = {field: rule.get("access", row["admin"]) for field in sorted(rule["fields"])}
            if rule:
                read["access_why"] = rule.get("why", "")
            if fields[kind]["open"]:
                read["open"] = fields[kind]["open"]
            topic["from" if source else "reads"][kind] = read
        if apart["by_command"]:
            topic["by a command"] = apart["by_command"]
        if apart["by_bridge"]:
            topic["by the bridge"] = apart["by_bridge"]
        if entry.get("note"):
            topic["note"] = entry["note"]
        topics[name] = topic
    for kind in sorted(set(reads) - set(seen)):
        faults.append(f"{kind[len(PREFIX):]} has the fate topic and no topic")
    # A read that stays a command although the legacy panel repeats it: what repeats it, and what the rebuild does.
    stay = {row["type"] for row in commands if row.get("class") == "read" and row.get("fate") == "command"}
    repeats = {}
    for bare, item in design.get("commands_with_a_repeat", {}).items():
        if PREFIX + bare not in stay:
            faults.append(f"commands_with_a_repeat names {bare}, which is no read with the fate command")
        if not item.get("repeat") or not item.get("then"):
            faults.append(f"commands_with_a_repeat for {bare} lacks its repeat or what the rebuild does")
        repeats[PREFIX + bare] = {"repeat": item.get("repeat", ""), "then": item.get("then", "")}
    counts = {"topics": len(topics), "reads": len(seen),
              "engine": sum(1 for t in topics.values() if t["side"] == "engine"),
              "bridge": sum(1 for t in topics.values() if t["side"] == "bridge"),
              "each role": sum(1 for t in topics.values() if t["access"] == "each role"),
              "administrator only": sum(1 for t in topics.values() if t["access"] == "administrator only"),
              "a stream for each role": sum(1 for t in topics.values() if t["access"] == "a stream for each role"),
              "reads with an open reply": sum(1 for t in topics.values() for r in t["reads"].values() if r.get("open")),
              "commands with a repeat": len(repeats)}
    return {"about": design["about"], "counts": counts, "faults": faults, "topics": topics, "commands_with_a_repeat": repeats}


def table_from_source(package: Path | None = None) -> dict:
    package = package or legacy_package()
    commands = json.loads((TABLES / "commands.json").read_text(encoding="utf-8"))["commands"]
    design = json.loads((TABLES / "topics-design.json").read_text(encoding="utf-8"))
    reader = Replies({p.stem: p.read_text(encoding="utf-8") for p in sorted(package.glob("*.py"))})
    wanted = {row["type"] for row in commands if row.get("fate") == "topic"}
    replies = {}
    for kind, (module, func) in reader.handlers().items():
        if kind in wanted:
            fields, open_ = reader.reply(module, func)
            replies[kind] = {"fields": fields, "open": open_}
    return build_table(commands, design, replies)


def render(table: dict) -> str:
    return json.dumps(table, indent=1) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--check", type=Path)
    args = parser.parse_args(argv)
    table = table_from_source()
    for fault in table["faults"]:
        print(f"FAULT {fault}")
    text = render(table)
    counts = ", ".join(f"{n} {name}" for name, n in table["counts"].items())
    if args.check:
        if table["faults"] or not args.check.exists() or args.check.read_text(encoding="utf-8") != text:
            print(f"FAIL: {args.check} is out of date, or the design has a fault. Run: python tools/conversion/topic_table.py --out {args.check}")
            return 1
        print(f"PASS: {args.check} is current: {counts}")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {args.out}: {counts}")
    return 1 if table["faults"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
