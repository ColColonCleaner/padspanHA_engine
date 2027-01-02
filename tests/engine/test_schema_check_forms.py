# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/schema/check_forms.py finds each form that a database script breaks, in small made-up scripts."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "schema" / "check_forms.py"


def _load():
    spec = importlib.util.spec_from_file_location("schema_check_forms", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check = _load()
SOUND = """-- The tags. `heard_ms` says when.
CREATE TABLE tag (
    -- The number of the row.
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    -- When a scanner heard the tag. NULL: never.
    heard_ms INTEGER,
    -- What the tag is.
    tag_type TEXT NOT NULL CHECK (tag_type IN ('key', 'bag'))
) STRICT;
"""


def _with(column: str) -> str:
    """The sound script with one more column."""
    return SOUND.replace("    -- What the tag is.\n", f"    {column}\n    -- What the tag is.\n")


FOUR = "    created_ms INTEGER NOT NULL,\n    created_by INTEGER NOT NULL,\n    updated_ms INTEGER NOT NULL,\n    updated_by INTEGER NOT NULL,\n"
# A script whose head holds the comment of the four columns, with one table that has them and one that the head names.
WHO = (
    "-- Four columns say it in each table: `created_ms`. These tables do not have the four columns. They are `heard`.\n--\n\n"
    + SOUND.replace("    -- What the tag is.\n", FOUR + "    -- What the tag is.\n")
    + "\n-- What was heard.\nCREATE TABLE heard (\n    -- The key.\n    id INTEGER PRIMARY KEY AUTOINCREMENT\n) STRICT;\n"
)


@pytest.mark.parametrize(
    "script",
    [
        pytest.param(SOUND, id="each column says it"),
        pytest.param(WHO, id="the head says it for the four columns of who and when"),
        pytest.param(
            _with("-- The x. NULL: no place.\n    x_m REAL,\n    -- The y.\n    y_m REAL,").replace(
                "'bag'))\n",
                "'bag')),\n    -- Both or none.\n    CONSTRAINT tag_place CHECK ((x_m IS NULL) = (y_m IS NULL))\n",
            ),
            id="one of two columns that are NULL together says it",
        ),
        pytest.param(
            _with("-- ---- the place. NULL: none.\n    -- The x.\n    x_m REAL,\n    -- The y.\n    y_m REAL,"),
            id="the group's heading says it",
        ),
        pytest.param(
            _with("-- The room.\n    room TEXT,").replace("says when.", "says when. NULL in a column: not known."),
            id="the table's comment says it",
        ),
        pytest.param(
            _with("-- Whose. It is not a foreign key: another system owns it.\n    person_id INTEGER NOT NULL,"),
            id="a number with a reason for no foreign key",
        ),
        pytest.param(
            _with("-- The manufacturer. NULL: not known.\n    make TEXT,"), id="the make of a device is not an old term"
        ),
        pytest.param(
            _with("-- The part.\n    part_number INTEGER NOT NULL CHECK (part_number BETWEEN 1 AND 9),"),
            id="a number that counts from 1",
        ),
        pytest.param(
            _with("-- The type in capitals.\n    capitals TEXT GENERATED ALWAYS AS (upper(tag_type)) VIRTUAL,")
            + "-- By the capitals.\nCREATE INDEX tag_by_capitals ON tag (capitals);\n",
            id="a computed column with an index",
        ),
        pytest.param(
            SOUND
            + "\n-- The words. A row is long, so the table keeps its rowid.\nCREATE TABLE word (\n    -- The word.\n    word TEXT PRIMARY KEY\n) STRICT;\n",
            id="a table with a reason for its rowid",
        ),
    ],
)
def test_a_script_that_keeps_each_form_has_no_finding(script) -> None:
    assert check.findings(script) == []


@pytest.mark.parametrize(
    ("script", "finding"),
    [
        (_with("room TEXT NOT NULL,"), "no comment: tag.room"),
        (_with("-- The room.\n    room TEXT,"), "no meaning for NULL: tag.room"),
        (
            SOUND.replace("'bag'))\n", "'bag')),\n    CONSTRAINT tag_id_is_no_time CHECK (id <> heard_ms)\n"),
            "no comment: tag_id_is_no_time",
        ),
        (SOUND.replace("'bag'))\n", "'bag')),\n    UNIQUE (id, tag_type)\n"), "no comment: tag: UNIQUE (id, tag_type)"),
        (SOUND + "CREATE INDEX tag_by_type ON tag (tag_type);\n", "no comment: tag_by_type"),
        (
            _with("-- The room. NULL: none.\n    room TEXT NOT NULL,"),
            "a meaning for NULL in a column that never holds it: tag.room",
        ),
        (_with("-- How often.\n    heard_count INTEGER NOT NULL,"), "no rule for _count: tag.heard_count"),
        (_with("-- How full.\n    charge_fraction REAL NOT NULL,"), "no rule for _fraction: tag.charge_fraction"),
        (
            _with("-- How full.\n    charge_fraction INTEGER NOT NULL CHECK (charge_fraction BETWEEN 0 AND 1),"),
            "a unit that is not a REAL: tag.charge_fraction",
        ),
        (
            _with("-- How full.\n    charge_percent REAL NOT NULL CHECK (charge_percent BETWEEN 0 AND 100),"),
            "a percentage instead of a fraction: tag.charge_percent",
        ),
        (_with("-- When.\n    lost_ms TEXT NOT NULL,"), "a time that is not an INTEGER: tag.lost_ms"),
        (_with("-- How far.\n    distance_m INTEGER NOT NULL,"), "a unit that is not a REAL: tag.distance_m"),
        (
            _with("-- Whose.\n    person_id INTEGER NOT NULL,"),
            "a number that references a row with no foreign key: tag.person_id",
        ),
        (
            _with("-- How.\n    found_by TEXT NOT NULL,"),
            "a name that ends in _by and references no author: tag.found_by",
        ),
        (
            _with("-- The part, from 0.\n    part_number INTEGER NOT NULL CHECK (part_number >= 0),"),
            "a number that does not count from 1: tag.part_number",
        ),
        (_with("-- The color.\n    tag_colour TEXT NOT NULL,"), "a British spelling: line 8: colour"),
        (SOUND.replace("says when.", "says when a scanner recognises it."), "a British spelling: line 1: recognises"),
        (
            SOUND + "-- By the type.\nCREATE INDEX types ON tag (tag_type);\n",
            "a name that does not start with its table: types",
        ),
        (
            _with("-- How full.\n    charge INTEGER NOT NULL CONSTRAINT full_limit CHECK (charge > 0),"),
            "a name that does not start with its table: full_limit",
        ),
        (_with("-- When. NULL: in use.\n    retired_ms INTEGER,"), "a column after retired_ms: tag.tag_type"),
        (
            SOUND.replace(
                "    -- The number of the row.\n",
                "    -- The color.\n    color_name TEXT NOT NULL,\n    -- The number of the row.\n",
            ),
            "a column before the id: tag.color_name",
        ),
        (
            _with("-- The place in the list.\n    list_position INTEGER NOT NULL,"),
            "a position that does not count from 0: tag.list_position",
        ),
        (_with("-- The hash.\n    photo_digest TEXT NOT NULL,"), "a term that the names do not use: photo_digest"),
        (_with("-- The theme.\n    saved_look TEXT NOT NULL,"), "a term that the names do not use: saved_look"),
        (
            _with("-- The type in capitals.\n    capitals TEXT GENERATED ALWAYS AS (upper(tag_type)) VIRTUAL,"),
            "a computed column that no key, index or check needs: tag.capitals",
        ),
        (SOUND.replace(" CHECK (tag_type IN ('key', 'bag'))", ""), "a type with no rule: tag.tag_type"),
        (
            SOUND.replace("    id INTEGER PRIMARY KEY AUTOINCREMENT,", "    id INTEGER PRIMARY KEY,"),
            "an id with no AUTOINCREMENT: tag",
        ),
        (
            SOUND + "CREATE TABLE word (\n    -- The word.\n    word TEXT PRIMARY KEY\n) STRICT;\n",
            "a key of another kind and no WITHOUT ROWID: word",
        ),
        # A table whose text the tool does not find in its own form, and a fault in the first of two tables.
        (SOUND + "CREATE TABLE word (word INTEGER PRIMARY KEY) STRICT;\n", "a table that the tool cannot read: word"),
        (
            _with("room TEXT NOT NULL,")
            + "\n-- The rooms.\nCREATE TABLE room (\n    -- The key.\n    id INTEGER PRIMARY KEY AUTOINCREMENT\n) STRICT;\n",
            "no comment: tag.room",
        ),
        (SOUND.replace("`heard_ms`", "`seen_ms`"), "a name in a comment that does not exist: line 1: seen_ms"),
        (SOUND.replace("says when.", "says when." + " x" * 60), "a long comment line: line 1"),
        (
            _with("-- When the engine made the row.\n    created_ms INTEGER NOT NULL,"),
            "an old term in a comment: line 7: made",
        ),
        (
            SOUND.replace("says when.", "says when. A person can remove a tag."),
            "an old term in a comment: line 1: remove",
        ),
        (_with("-- When the engine created the row.\n    made_ms INTEGER NOT NULL,"), "an old term in a name: made_ms"),
        (WHO.replace("    updated_ms INTEGER NOT NULL,\n", ""), "no who and when: tag"),
        (
            WHO.replace("They are `heard`.", "They are `heard` and `tag`."),
            "the head says that a table lacks who and when, and it has them: tag",
        ),
    ],
)
def test_each_form_that_a_script_leaves_is_one_finding(script, finding) -> None:
    assert check.findings(script) == [finding]


def test_the_tool_exits_with_1_for_a_finding_and_with_0_for_none(tmp_path, capsys) -> None:
    script = tmp_path / "made_up.sql"
    script.write_text(SOUND, encoding="utf-8")
    assert check.main([str(script)]) == 0
    script.write_text(_with("room TEXT NOT NULL,"), encoding="utf-8")
    assert check.main([str(script)]) == 1
    assert "no comment: tag.room" in capsys.readouterr().out
