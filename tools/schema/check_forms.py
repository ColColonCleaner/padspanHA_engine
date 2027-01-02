#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Check that a database script keeps the forms that the head of schema.sql promises.

    python tools/schema/check_forms.py          check schema.sql and capture.sql in custom_components/padspan_ha/engine/storage/
    python tools/schema/check_forms.py FILE     check another script

The tool loads the script into a database in memory and reads its comments.
It prints one line for each finding, and it exits with 1 when it has one. The
forms are:

    a comment for each column, with the meaning of NULL where a column can hold NULL. The heading of a group and
    the comment of the table can say it for several columns. Where a table rule makes columns NULL together, one says
    it for all of them
    a comment for each rule and each key of a table, and for each index and each trigger
    a rule for each count, each share, each color and each type
    a REAL from 0 to 1 for each share, in a column that ends in `_fraction`, and no column with a percentage. A place on
    an image has no rule, because its heading says what it is
    an INTEGER of milliseconds for each time, and a REAL for each length and each signal strength
    a foreign key for each number that references a row, or a comment that says why there is none
    AUTOINCREMENT for each `id`, and WITHOUT ROWID for each table with another key, or a comment that says why the
    table keeps its rowid
    a comment names only a table, a column or a word that exists, and it fits in 125 characters
    one meaning for an ending: `_by` is a foreign key to `author`, `_number` counts from 1, `_position` counts from 0, and a hash ends in `_sha256`
    a column that SQLite computes only where a key, an index or a check needs it
    the name of the table at the start of each name of a rule, an index and a trigger
    `id` as the first column, and `retired_ms` right before the four columns of who and when
    American spelling in each name, each word of a list and each comment
    one verb for one operation on a row, from the list in the script's head. Neither a comment nor a name has one of the
    terms that the list replaces
    the four columns of who and when in each table, except in the tables that the script's head names. The head holds the
    comment of the four
"""

from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

SCHEMA = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "engine" / "storage" / "schema.sql"
CAPTURE = SCHEMA.with_name("capture.sql")
COMMENT_WIDTH = 125
# The terms that the verbs in the script's head replace: create, delete, reference and drop.
OLD_WORDS = (
    "made|gone|links?|linked|removes|removed|(?<!to )remove"  # "to remove" is in the list, where it explains two verbs
)
# A shortened word, two other terms for a hash, another term for a style, and terms for which Home Assistant has its own.
SHORT_WORDS = "config|digest|hash|look|receiver|robovac|maker|storey"
BRITISH = re.compile(
    r"(?<![a-z])(?:[a-z]*(?:colour|favour|behaviour|neighbour|honour)[a-z]*|(?:centi|milli|kilo)?metres?|centres?|centred|grey|licences?|judgement|"
    r"catalogues?|analys(?:e|ed|es)|(?:recogn|organ|real|normal|optim|minim|maxim|summar|synchron|initial|visual|categor)is(?:e|ed|es|ing|ation)|"
    r"travell(?:ed|er|ing)|cancell(?:ed|ing)|labell(?:ed|ing)|modell(?:ed|ing)|programmes?|learnt)(?![a-z])",
    re.I,
)
# What the rule of a column with one of these endings holds.
RULED_ENDINGS = {"_count": "CHECK", "_fraction": "BETWEEN 0", "_color": "GLOB '#"}
# Who created a row and when, and who last updated it.
WHO_AND_WHEN = ("created_ms", "created_by", "updated_ms", "updated_by")
HEAD_NAMES_THEM = "Four columns say it in each table"
TABLES = "SELECT name, sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"


def _null_together(body: str) -> dict[str, set[str]]:
    """For each column that a rule of the table makes NULL with others: all of them, itself included."""
    groups: dict[str, set[str]] = {}
    for one, other in re.findall(r"\((\w+) IS NULL\) = \((\w+) IS NULL\)", body):
        joined = groups.get(one, {one}) | groups.get(other, {other})
        groups.update(dict.fromkeys(joined, joined))
    return groups


def _who_and_when_findings(db: sqlite3.Connection, text: str, tables: list[str]) -> list[str]:
    """The tables that lack one of the four columns and that the head does not name, and the ones that it names wrongly."""
    if HEAD_NAMES_THEM not in text:
        return []
    paragraph = re.search(r"tables do not have the four columns\.(.*?)\n--\n", text, re.S)
    named = set(re.findall(r"`(\w+)`", paragraph[1] if paragraph else ""))
    lack = {
        table
        for table in tables
        if not set(WHO_AND_WHEN) <= {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
    }
    return [f"no who and when: {table}" for table in lack - named] + [
        f"the head says that a table lacks who and when, and it has them: {table}"
        for table in named & set(tables) - lack
    ]


def _column_findings(
    db: sqlite3.Connection, table: str, above: str, body: str, said_by_head: tuple[str, ...]
) -> list[str]:
    """The findings in the columns of one table, from its comment and from the text between its parentheses."""
    together = _null_together(body)
    says_null: set[str] = set()  # the columns whose comment or group says what NULL means
    silent: list[str] = []  # the columns that can hold NULL and do not say it themselves
    found: list[str] = []
    # name, type, NOT NULL, default, place in the key, hidden: a generated column has a value above 0 in the last one
    info = {row[1]: row for row in db.execute(f"PRAGMA table_xinfo({table})")}
    references = {row[3]: row[2] for row in db.execute(f"PRAGMA foreign_key_list({table})")}
    code = " ".join(line for line in body.split("\n") if not line.strip().startswith("--"))
    code += " ".join(
        row[0]
        for row in db.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = ? AND sql IS NOT NULL", (table,)
        )
    )
    lines = body.split("\n")
    comment: list[str] = []
    group = ""  # the heading of a group of columns, which can say what NULL means for each one
    for at, line in enumerate(text.strip() for text in lines):
        if line.startswith("-- ----"):
            if at == 0 or not lines[at - 1].strip().startswith("-- ----"):
                group = ""
            group += " " + line
            comment = []
            continue
        if line.startswith("--"):
            comment.append(line[2:].strip())
            continue
        said, comment = " ".join(comment), []
        if not said and (rule := re.match(r"(?:CONSTRAINT (\w+)|(PRIMARY KEY|UNIQUE|FOREIGN KEY) (\(.*?\)))", line)):
            found.append(f"no comment: {rule[1] or f'{table}: {rule[2]} {rule[3]}'}")
        match = re.match(r"([a-z]\w*)\s+(INTEGER|TEXT|REAL|BLOB|ANY)\b(.*)", line)
        if not match or match.group(1) not in info:
            continue
        name, kind, rest = match.groups()
        if name in said_by_head:
            continue
        _at, _name, _type, not_null, _default, in_key, hidden = info[name]
        generated = hidden != 0
        nullable = not (not_null or in_key or generated or "PRIMARY KEY" in rest)
        if not said:
            found.append(f"no comment: {table}.{name}")
        if "NULL" in said + group:
            says_null.add(name)
        elif nullable:
            silent.append(name)
        if not nullable and not generated and re.search(r"\bNULL: ", said):
            found.append(f"a meaning for NULL in a column that never holds it: {table}.{name}")
        for ending, need in RULED_ENDINGS.items():
            if (name.endswith(ending) or name == ending[1:]) and not name.endswith(("x_fraction", "y_fraction")):
                rules = " ".join([rest, *(row for row in lines if f"{table}_{name}_" in row)])
                if need not in rules:
                    found.append(f"no rule for {ending}: {table}.{name}")
        if name.endswith("_ms") and kind != "INTEGER":
            found.append(f"a time that is not an INTEGER: {table}.{name}")
        if name.endswith("_by") and references.get(name) != "author":
            found.append(f"a name that ends in _by and references no author: {table}.{name}")
        if (
            name.endswith("_number")
            and name not in references
            and not re.search(rf"{name} (>= 1\b|BETWEEN 1 AND)", rest)
        ):
            found.append(f"a number that does not count from 1: {table}.{name}")
        if (
            name.endswith("_position")
            and kind == "INTEGER"
            and name not in references
            and not re.search(rf"{name} (>= 0\b|BETWEEN 0 AND)", rest)
        ):
            found.append(f"a position that does not count from 0: {table}.{name}")
        if generated and len(re.findall(rf"\b{name}\b", code)) < 2:
            found.append(f"a computed column that no key, index or check needs: {table}.{name}")
        if "percent" in name:
            found.append(f"a percentage instead of a fraction: {table}.{name}")
        if name.endswith(("_m", "_db", "_dbm", "_fraction")) and kind != "REAL" and name != "transmit_power_dbm":
            found.append(f"a unit that is not a REAL: {table}.{name}")
        if name.endswith("_id") and kind == "INTEGER" and name not in references and "not a foreign key" not in said:
            found.append(f"a number that references a row with no foreign key: {table}.{name}")
        if (
            kind == "TEXT"
            and name.endswith("_type")
            and not generated
            and name not in references
            and not any(word in rest for word in ("IN (", "_form", "_limit"))
        ):
            found.append(f"a type with no rule: {table}.{name}")
    if "NULL in a column:" not in above:
        found += [
            f"no meaning for NULL: {table}.{name}" for name in silent if not together.get(name, set()) & says_null
        ]
    names = [name for name in info if name not in WHO_AND_WHEN]
    if "id" in names and names[0] != "id":
        found.append(f"a column before the id: {table}.{names[0]}")
    if "retired_ms" in names and names[-1] != "retired_ms":
        found.append(f"a column after retired_ms: {table}.{names[-1]}")
    found += [
        f"a name that does not start with its table: {rule}"
        for rule in re.findall(r"CONSTRAINT (\w+)", body)
        if not rule.startswith(f"{table}_")
    ]
    if re.search(r"^    id +INTEGER PRIMARY KEY,", body, re.M):
        found.append(f"an id with no AUTOINCREMENT: {table}")
    return found


def findings(text: str) -> list[str]:
    """Each place where the script breaks a form, in alphabetical order."""
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(text)
    found: list[str] = []
    comments: dict[str, str] = {}
    said_by_head = WHO_AND_WHEN if HEAD_NAMES_THEM in text else ()
    for above, table, body in re.findall(r"((?:^--[^\n]*\n)*)^CREATE TABLE (\w+) \(\n(.*?)^\)", text, re.M | re.S):
        comments[table] = " ".join(line.lstrip("- ") for line in above.split("\n"))
        found += _column_findings(db, table, comments[table], body, said_by_head)
    tables = db.execute(TABLES).fetchall()
    found += [f"a table that the tool cannot read: {name}" for name, _sql in tables if name not in comments]
    found += _who_and_when_findings(db, text, [name for name, _sql in tables])
    found += [
        f"no comment: {name}"
        for above, name in re.findall(r"^(.*)\nCREATE (?:UNIQUE )?(?:INDEX|TRIGGER) (\w+)", text, re.M)
        if not above.startswith("--")
    ]
    found += [
        f"a name that does not start with its table: {name}"
        for name, table in db.execute(
            "SELECT name, tbl_name FROM sqlite_master WHERE type IN ('index', 'trigger') AND sql IS NOT NULL"
        )
        if not name.startswith(f"{table}_")
    ]
    known = {row[0] for row in db.execute("SELECT name FROM sqlite_master")}
    for name, sql in tables:
        columns = db.execute(f"PRAGMA table_xinfo({name})").fetchall()
        known.update(row[1] for row in columns)
        key = [row for row in columns if row[5]]
        if (
            not (len(key) == 1 and key[0][2] == "INTEGER")
            and "WITHOUT ROWID" not in sql.rsplit(")", 1)[1]
            and "rowid" not in comments.get(name, "")
        ):
            found.append(f"a key of another kind and no WITHOUT ROWID: {name}")
    found += [f"an old term in a name: {name}" for name in known if re.search(rf"(^|_)({OLD_WORDS})(_|$)", name)]
    found += [
        f"a term that the names do not use: {name}" for name in known if re.search(rf"(^|_)({SHORT_WORDS})(_|$)", name)
    ]
    for number, line in enumerate(text.split("\n"), 1):
        found += [f"a British spelling: line {number}: {word}" for word in BRITISH.findall(line)]
        if not line.strip().startswith("--"):
            continue
        for word in re.findall(r"`([a-z][a-z0-9]*(?:_[a-z0-9]+)+)`", line):
            if word not in known and f"'{word}'" not in text:
                found.append(f"a name in a comment that does not exist: line {number}: {word}")
        found += [
            f"an old term in a comment: line {number}: {word}" for word in re.findall(rf"\b({OLD_WORDS})\b", line, re.I)
        ]
        if len(line) > COMMENT_WIDTH:
            found.append(f"a long comment line: line {number}")
    return sorted(found)


def main(argv: list[str]) -> int:
    failed = False
    for path in [Path(argv[0])] if argv else [SCHEMA, CAPTURE]:
        found = findings(path.read_text(encoding="utf-8"))
        for line in found:
            print(line)
        print(f"{'FAIL' if found else 'PASS'}: {path.name} has {len(found)} findings")
        failed = failed or bool(found)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
