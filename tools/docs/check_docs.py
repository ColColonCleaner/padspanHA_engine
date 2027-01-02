#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Check the numbers, the links, the names of tables and the wording in the design documents.

    python tools/docs/check_docs.py          check docs/, CONVERSION_PLAN.md and README.md
    python tools/docs/check_docs.py ROOT     check the same files below another folder

A design document is a file `NN_TITLE.md` in `docs/`. The tool prints one line
for each finding, and it exits with 1 when it has one. The rules are:

    the one header of level 1 has the document's number, such as `# 3. The engine`
    every other header has a number that starts with the document's number and has one part for each level, such as
    `### 3.28.11 The title` at level 3, and the numbers count up from 1 with no gap
    a link to a file names a file that exists, by a path from the linking file
    a link to a header gives the header's text with `%20` for each space, and the header exists
    the label of a link to a numbered header holds the number, because a reader on GitHub finds the header by it
    inline code that starts with the first word of a table's name and an underscore, such as `room_corner`, is a name or a
    value of the database's script, and `room.name` names a column of that table
    in a list whose last heading is `Tables`, each name in inline code is a name of the database's script. When the
    documents have such a list, they name every table of the script
    no document, and no comment in the database's script, uses a phrase that makes a reader stop, such as `each other row`
    for `every other row`. HARD_PHRASES holds each one with its plain form

A fenced block and inline code are not text of the document, so the other rules
skip them.
"""

from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]
DOCUMENT = re.compile(r"(\d\d)_[A-Z0-9_]+\.md")
HEADER = re.compile(r"(#{1,6}) +(.*?) *$")
NUMBERED = re.compile(r"(\d+(?:\.\d+)*)\.? +(\S.*)")
LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")
SCHEMA = Path("custom_components", "padspan_ha", "engine", "storage", "schema.sql")
# The script for the file of one capture. The documents name its tables like those of the database.
CAPTURE = SCHEMA.with_name("capture.sql")
# A phrase that a new reader first understands in the wrong sense, and its plain form.
HARD_PHRASES = (
    (re.compile(r"\beach other (?!(?:and|as|at|by|for|from|in|on|or|to|up|when|with)\b)[a-z]+", re.I), "every other"),
    (re.compile(r"(?<!at )(?<!only )(?<!same )\bone time\b(?! (?:for|on|in|of)\b)", re.I), "once"),
    (re.compile(r"(?<!there )\b(?:is|are|was|were) no (?!larger|later|longer|more|smaller)[a-z]+", re.I), "is not a"),
    (re.compile(r"\bwith no word\b", re.I), "silently"),
    (re.compile(r"\bname of then\b", re.I), "the name that it had"),
    (re.compile(r"\b(?:(?:an?|another|its|own|same|saved|the) looks?|views and looks)\b", re.I), "style"),
    # `In` means inside. An event or a period takes another preposition.
    (
        re.compile(
            r"\bin (?:an?|the|this|that|each|every|one|its|no)(?: [a-z]+)? (?:clean|outing|standstill|restart|upgrade|merge|restore)s?\b(?! (?:guide|page|table|row|list|code))",
            re.I,
        ),
        "during",
    ),
    (re.compile(r"\bat (?:an?|the|each|every) (?:read|merge|save|solve|fit|restart|upgrade)\b(?!')", re.I), "during"),
    (re.compile(r"\b(?:period|time|span) in which\b", re.I), "when"),
    (re.compile(r"\btwo times (?:at most|or more|each|every|an?)\b", re.I), "twice"),
    (re.compile(r"\beach \d+ ?(?:ms|s|minutes?|seconds?|hours?|days?|weeks?|months?)\b", re.I), "every"),
    (re.compile(r"(?<!is )(?<!are )(?<!was )\bno person\b", re.I), "nobody"),
    (re.compile(r"\bthe ones? of\b", re.I), "that of"),
    (
        re.compile(
            r"\bother way round\b|\b(?:ring|line|lines|sphere|area|wall|walls|way) round (?:an?|the|one)\b", re.I
        ),
        "around",
    ),
    # A word of an earlier version, and the name that Home Assistant's documentation gives the same thing.
    (re.compile(r"\breceivers?\b", re.I), "scanner"),
    (re.compile(r"\brobovacs?\b", re.I), "vacuum"),
    (re.compile(r"\bmakers?\b", re.I), "manufacturer"),
    (re.compile(r"\bstorey\b", re.I), "floor"),
    (re.compile(r"\bphone keys?\b", re.I), "Identity Resolving Key"),
    (re.compile(r"\bbuilding elements?\b", re.I), "floor component"),
)
NAME = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*(?:\.[a-z][a-z0-9_]*)?")


def _lines(text: str) -> list[tuple[int, str]]:
    """Each line outside a fenced block with its number, with the inline code taken out."""
    found: list[tuple[int, str]] = []
    fence = ""
    for number, line in enumerate(text.split("\n"), 1):
        mark = re.match(r" *(`{3,}|~{3,})", line)
        if fence:
            if mark and mark.group(1).startswith(fence):
                fence = ""
            continue
        if mark:
            fence = mark.group(1)
            continue
        found.append((number, re.sub(r"`[^`]*`", "", line)))
    return found


def headers(text: str) -> list[tuple[int, int, str]]:
    """Each header with its line, its level and its text. The text keeps its inline code."""
    raw = text.split("\n")
    return [
        (number, len(match.group(1)), match.group(2))
        for number, line in _lines(text)
        if line.startswith("#") and (match := HEADER.match(raw[number - 1]))
    ]


def _number_findings(name: str, own: int, text: str) -> list[str]:
    """The headers of one design document whose number is not the next one."""
    found: list[str] = []
    counts: list[int] = []  # the number of the last header at each level
    for line, level, title in headers(text):
        match = NUMBERED.fullmatch(title)
        if not counts:
            counts = [own]
            wanted = f"{own}"
            if level != 1:
                found.append(f"{name}:{line}: the first header has level 1")
        elif level == 1:
            found.append(f"{name}:{line}: a document has one header of level 1")
            continue
        elif level > len(counts) + 1:
            found.append(f"{name}:{line}: a header of level {level} is below one of level {len(counts)}")
            continue
        else:
            counts = counts[:level]
            counts = [*counts[: level - 1], counts[level - 1] + 1] if len(counts) == level else [*counts, 1]
            wanted = ".".join(str(count) for count in counts)
        if match is None or match.group(1) != wanted:
            found.append(f"{name}:{line}: the number of the header is {wanted}: {title}")
    if not counts:
        found.append(f"{name}: a design document has headers")
    return found


def _link_findings(root: Path, path: Path, texts: dict[Path, str]) -> list[str]:
    """The links of one file that lead nowhere, or whose label lacks the header's number."""
    name = path.relative_to(root).as_posix()
    found: list[str] = []
    for line, text in _lines(texts[path]):
        for label, target in LINK.findall(text):
            if re.match(r"[a-z][a-z0-9+.-]*:", target):  # an address on the web
                continue
            file, _, fragment = target.partition("#")
            other = (path.parent / unquote(file)).resolve() if file else path
            if not other.exists():
                found.append(f"{name}:{line}: no such file: {target}")
                continue
            if not fragment:
                continue
            if other not in texts:
                texts[other] = other.read_text(encoding="utf-8")
            title = unquote(fragment)
            if title not in {header for _line, _level, header in headers(texts[other])}:
                found.append(f"{name}:{line}: no such header: {target}")
                continue
            match = NUMBERED.fullmatch(title)
            if match and not re.search(rf"(?<![\d.]){re.escape(match.group(1))}(?![\d]|\.\d)", label):
                found.append(f"{name}:{line}: the label names the number {match.group(1)}: [{label}]")
    return found


def schema_names(script: str) -> tuple[dict[str, set[str]], set[str]]:
    """The columns of each table and view, and every other name and listed value of the script."""
    database = sqlite3.connect(":memory:")
    database.executescript(script)
    objects = database.execute("SELECT name, type FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchall()
    tables = {
        name: {row[1] for row in database.execute(f"PRAGMA table_xinfo({name})")}
        for name, kind in objects
        if kind in ("table", "view")
    }
    database.close()
    others = (
        {name for name, _kind in objects}
        | set(re.findall(r"CONSTRAINT (\w+)", script))
        | set(re.findall(r"'(\w+)'", script))
    )
    return tables, others.union(*tables.values())


def _name_findings(name: str, text: str, tables: dict[str, set[str]], others: set[str]) -> list[str]:
    """The names in inline code that read as names in the database and are not."""
    first = {table.split("_")[0] for table in tables}
    found: list[str] = []
    raw = text.split("\n")
    for line, _text in _lines(text):
        for code in re.findall(r"`([^`]+)`", raw[line - 1]):
            if not NAME.fullmatch(code):
                continue
            table, _, column = code.partition(".")
            if column:
                wrong = (
                    column not in tables[table]
                    if table in tables
                    else "_" in table
                    and (table.split("_")[0] in first or any(column in columns for columns in tables.values()))
                )
            else:
                wrong = "_" in code and code.split("_")[0] in first and code not in others
            if wrong:
                found.append(f"{name}:{line}: the database has no {code}")
    return found


def listed_tables(text: str) -> list[tuple[int, str]]:
    """Each name in the last column of a list whose last heading is `Tables`, with its line."""
    found: list[tuple[int, str]] = []
    inside = False
    for number, line in enumerate(text.split("\n"), 1):
        cells = [cell.strip() for cell in line.strip().strip("|").split(" | ")] if line.startswith("|") else []
        inside = bool(cells) and (inside or cells[-1] == "Tables")
        if inside and len(cells) > 1:
            found += [(number, code) for code in re.findall(r"`([^`]+)`", cells[-1])]
    return found


def _list_findings(texts: dict[str, str], tables: dict[str, set[str]], others: set[str]) -> list[str]:
    """The names in the lists of tables that the database does not have, and the tables that no document names."""
    listed = [(name, line, code) for name, text in texts.items() for line, code in listed_tables(text)]
    if not listed:
        return []
    found = [
        f"{name}:{line}: a list of tables names {code}, and the database does not have it"
        for name, line, code in listed
        if code not in others
    ]
    named = {code for text in texts.values() for code in re.findall(r"`([^`]+)`", text)}
    return found + [f"no document names the table {table}" for table in sorted(set(tables) - named)]


def schema_parts(script: str) -> dict[str, set[str]]:
    """The tables and views of each part of the script, by the title of the part, in the order of the script."""
    parts: dict[str, set[str]] = {}
    title = ""
    for line in script.split("\n"):
        if match := re.fullmatch(r"-- =+ \d+\. (.+)", line):
            title = match.group(1)
            parts[title] = set()
        elif title and (match := re.match(r"CREATE (?:TABLE|VIEW) (\w+)", line)):
            parts[title].add(match.group(1))
    return parts


def _part_findings(name: str, text: str, script: str) -> list[str]:
    """The differences between the parts of the script and the sections of the document that lists the tables by their part."""
    parts = schema_parts(script)
    start = next((line for line, level, title in headers(text) if level == 2 and title.endswith(" The tables")), None)
    if start is None or not parts:
        return []
    end = next((line for line, level, _title in headers(text) if level == 2 and line > start), len(text))
    titles = [
        (line, numbered[2])
        for line, level, title in headers(text)
        if level == 3 and start < line < end and (numbered := NUMBERED.fullmatch(title))
    ]
    found = []
    if [title for _line, title in titles] != list(parts):
        found.append(f"{name}:{start}: the sections are not the parts of the script: {', '.join(parts)}")
    every = set().union(*parts.values())
    for (line, title), (stop, _next) in zip(titles, [*titles[1:], (end, "")], strict=True):
        listed = {code for number, code in listed_tables(text) if line < number < stop} & every
        for table in sorted(listed ^ parts.get(title, set())):
            found.append(
                f"{name}:{line}: {table} is {'not ' if table in listed else ''}in the part `{title}` of the script"
            )
    return found


def _wording_findings(name: str, lines: list[tuple[int, str]]) -> list[str]:
    """The hard phrases in the lines of one file."""
    return [
        f"{name}:{line}: write `{plain}` and not `{phrase}`"
        for line, text in lines
        for hard, plain in HARD_PHRASES
        for phrase in hard.findall(text)
    ]


def findings(root: Path) -> list[str]:
    """Each place where a document breaks a rule, in the order of the files."""
    root = root.resolve()
    documents = sorted((root / "docs").glob("*.md"))
    texts = {
        path: path.read_text(encoding="utf-8")
        for path in [*documents, *(root / name for name in ("CONVERSION_PLAN.md", "README.md"))]
        if path.exists()
    }
    found = [] if documents else ["docs/: the tool found no document to check"]
    numbers: dict[int, str] = {}
    scripts = {
        path.name: (root / path).read_text(encoding="utf-8") for path in (SCHEMA, CAPTURE) if (root / path).exists()
    }
    tables, others = schema_names("\n".join(scripts.values()))
    for path in documents:
        match = DOCUMENT.fullmatch(path.name)
        if match is None:
            found.append(f"docs/{path.name}: a design document has a name such as 01_ARCHITECTURE.md")
            continue
        own = int(match.group(1))
        if own in numbers:
            found.append(f"docs/{path.name}: {numbers[own]} has the same number")
        numbers[own] = path.name
        found += _number_findings(f"docs/{path.name}", own, texts[path])
        found += _name_findings(f"docs/{path.name}", texts[path], tables, others)
    if tables:
        found += _list_findings({f"docs/{path.name}": texts[path] for path in documents}, tables, others)
        for path in documents:
            found += _part_findings(f"docs/{path.name}", texts[path], scripts.get(SCHEMA.name, ""))
    for path in list(texts):
        found += _link_findings(root, path, texts)
        if path in documents or path.parent == root:
            found += _wording_findings(path.relative_to(root).as_posix(), _lines(texts[path]))
    for name, script in scripts.items():
        rows = enumerate(script.split("\n"), 1)
        found += _wording_findings(
            name, [(number, re.sub(r"`[^`]*`", "", row)) for number, row in rows if row.lstrip().startswith("--")]
        )
    return found


def main(argv: list[str]) -> int:
    root = Path(argv[0]) if argv else ROOT
    count = len(list((root / "docs").glob("*.md")))
    found = findings(root)
    for line in found:
        print(line)
    print(f"{'FAIL' if found else 'PASS'}: {count} design documents, {len(found)} findings")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
