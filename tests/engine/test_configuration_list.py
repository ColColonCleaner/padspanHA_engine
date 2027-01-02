"""The list of the configuration keys in docs/reference/CONFIGURATION.md: each key has the form that the schema takes, and a default that fits its value."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).parents[2]
LIST = (ROOT / "docs/reference/CONFIGURATION.md").read_text(encoding="utf-8")
SCHEMA = (ROOT / "custom_components/padspan_ha/engine/storage/schema.sql").read_text(encoding="utf-8")
ROWS = re.findall(r"^\| `([^`]+)` \| (.+?) \| (.+?) \| (FN\d{3}) \| (.+?) \|$", LIST, re.M)


def test_each_line_of_a_table_of_keys_is_read() -> None:
    lines = [
        line
        for line in LIST.split("## Old keys that are not configuration keys")[0].splitlines()
        if line.startswith("| `")
    ]
    assert len(lines) == len(ROWS) > 100


def test_each_key_is_there_one_time_and_the_schema_takes_it() -> None:
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA)
    db.execute("PRAGMA foreign_keys = OFF")
    for key, *_rest in ROWS:
        # The primary key refuses a key that the list has twice.
        db.execute("INSERT INTO configuration_general VALUES (?, 1, 1, 1, 1, 1)", (key,))


def test_each_default_fits_the_value() -> None:
    for key, value, default, _function, _old in ROWS:
        words = re.findall(r"'([^']+)'", value)
        if default == "none":
            continue
        if value.startswith("mark"):
            assert default in ("0", "1"), key
        elif words:
            assert default.strip("'") in words, key
        elif match := re.match(r"(-?[\d.]+) to (-?[\d.]+)", value):
            assert float(match[1]) <= float(default) <= float(match[2]), key
        elif match := re.match(r"([\d., ]+) or ([\d.]+)", value):
            assert float(default) in [float(n) for n in (*match[1].split(","), match[2]) if n.strip()], key
        else:
            assert value.startswith(("text", "1 or more")), key


def test_each_function_of_the_list_exists() -> None:
    functions = set(
        re.findall(r"^### (FN\d{3}) ", (ROOT / "docs/reference/FUNCTIONS.md").read_text(encoding="utf-8"), re.M)
    )
    assert {row[3] for row in ROWS} <= functions


def test_each_configuration_key_that_the_schema_names_is_in_the_list() -> None:
    comments = " ".join(
        line.strip().removeprefix("--").strip() for line in SCHEMA.splitlines() if line.strip().startswith("--")
    )
    named = set(re.findall(r"configuration key '([a-z0-9_]+)'", comments))
    assert named
    assert named <= {row[0] for row in ROWS}


def test_each_table_and_column_that_takes_an_old_key_exists() -> None:
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA)
    places = " ".join(
        line.split(" | ")[-1]
        for line in LIST.split("## Old keys that are not configuration keys")[1].splitlines()
        if line.startswith("| `")
    )
    tables = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    for name in set(re.findall(r"`([a-z0-9_.]+)`", places)) - {row[0] for row in ROWS}:
        table, _, column = name.partition(".")
        if table.endswith("_") or not column:
            assert any(t.startswith(table) for t in tables), name
        else:
            assert column in {c[1] for c in db.execute(f"PRAGMA table_xinfo({table})")}, name
