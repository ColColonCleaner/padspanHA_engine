# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/docs/check_docs.py finds each wrong number, dead link and stale name, in small made-up documents."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "docs" / "check_docs.py"


def _load():
    spec = importlib.util.spec_from_file_location("docs_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check = _load()
ONE = "# 1. The house\n\nText.\n\n## 1.1 The rooms\n\n### 1.1.1 The kitchen\n\n### 1.1.2 The hall\n\n## 1.2 The floors\n\n### 1.2.1 The `ground` floor\n"


@pytest.fixture
def found(tmp_path):
    """The findings for a set of files, given by their names below the root."""

    def _found(**files: str) -> list[str]:
        (tmp_path / "docs").mkdir()
        for name, text in files.items():
            folder = tmp_path if name in ("README", "CONVERSION_PLAN") else tmp_path / "docs"
            (folder / f"{name}.md").write_text(text, encoding="utf-8")
        return check.findings(tmp_path)

    return _found


def test_a_set_with_right_numbers_and_links_has_no_finding(found) -> None:
    two = (
        "# 2. The garden\n\nRead [1.1.2 The hall](./01_HOUSE.md#1.1.2%20The%20hall), [the house](./01_HOUSE.md), [2.1](#2.1%20The%20shed) and "
        "[a page](https://example.org/x#y).\n\n```text\n# no header\n[no link](./nothing.md)\n```\n\nThe form is `[label](./nothing.md)`.\n\n## 2.1 The shed\n"
    )
    plan = "# The plan\n\n## Phase 1\n\nSee [1.2 The floors](./docs/01_HOUSE.md#1.2%20The%20floors) and [Phase 1](#Phase%201).\n"
    assert found(**{"01_HOUSE": ONE, "02_GARDEN": two, "CONVERSION_PLAN": plan}) == []


@pytest.mark.parametrize(
    ("text", "finding"),
    [
        (ONE.replace("## 1.2 ", "## 1.3 "), "docs/01_HOUSE.md:11: the number of the header is 1.2: 1.3 The floors"),
        (
            ONE.replace("### 1.1.2 ", "### 1.1.1 "),
            "docs/01_HOUSE.md:9: the number of the header is 1.1.2: 1.1.1 The hall",
        ),
        (
            ONE.replace("### 1.2.1 ", "### "),
            "docs/01_HOUSE.md:13: the number of the header is 1.2.1: The `ground` floor",
        ),
        (ONE.replace("# 1. ", "# 2. ", 1), "docs/01_HOUSE.md:1: the number of the header is 1: 2. The house"),
        (ONE + "\n# 1. Again\n", "docs/01_HOUSE.md:15: a document has one header of level 1"),
        (ONE + "\n##### 1.2.1.1.1 Too deep\n", "docs/01_HOUSE.md:15: a header of level 5 is below one of level 3"),
        (ONE + "\n[gone](./02_GARDEN.md)\n", "docs/01_HOUSE.md:15: no such file: ./02_GARDEN.md"),
        (ONE + "\n[1.4](#1.4%20The%20roof)\n", "docs/01_HOUSE.md:15: no such header: #1.4%20The%20roof"),
        (
            ONE + "\n[the floors](#1.2%20The%20floors)\n",
            "docs/01_HOUSE.md:15: the label names the number 1.2: [the floors]",
        ),
        # The number of a header below it is not the number of the header.
        (ONE + "\n[1.2.1](#1.2%20The%20floors)\n", "docs/01_HOUSE.md:15: the label names the number 1.2: [1.2.1]"),
        ("No header.\n", "docs/01_HOUSE.md: a design document has headers"),
    ],
)
def test_each_rule_that_a_document_leaves_is_one_finding(found, text, finding) -> None:
    assert found(**{"01_HOUSE": text}) == [finding]


def test_a_name_that_the_database_does_not_have_is_a_finding(found, tmp_path) -> None:
    script = tmp_path / check.SCHEMA
    script.parent.mkdir(parents=True)
    script.write_text(
        "CREATE TABLE room (id INTEGER PRIMARY KEY, name TEXT);\n"
        "CREATE TABLE room_corner (room_id INTEGER, corner_type TEXT CONSTRAINT room_corner_words CHECK (corner_type IN ('room_edge')));\n",
        encoding="utf-8",
    )
    right = "`room`, `room_corner`, `room_corner.room_id`, `room_id`, `room_edge`, `room_corner_words`, `room_`, `house_job`, `room.name`, `padspan.db`"
    assert found(
        **{
            "01_HOUSE": ONE
            + f"\n{right}\n\n`room_wall` and `room.title`, `old_wall.room_id`\n\n```text\n`room_wall`\n```\n"
        }
    ) == [
        "docs/01_HOUSE.md:17: the database has no room_wall",
        "docs/01_HOUSE.md:17: the database has no room.title",
        "docs/01_HOUSE.md:17: the database has no old_wall.room_id",
    ]


def test_a_list_of_tables_names_each_table_and_no_other_one(found, tmp_path) -> None:
    script = tmp_path / check.SCHEMA
    script.parent.mkdir(parents=True)
    script.write_text(
        "CREATE TABLE room (id INTEGER PRIMARY KEY);\nCREATE TABLE floor (id INTEGER PRIMARY KEY);\n", encoding="utf-8"
    )
    table = "\n| Part, by `its_word` | Tables |\n|---|---|\n| The rooms | `room`, `old_room` |\n\n| Part | Fact |\n|---|---|\n| The roof | `high_roof` |\n"
    assert found(**{"01_HOUSE": ONE + table}) == [
        "docs/01_HOUSE.md:17: a list of tables names old_room, and the database does not have it",
        "no document names the table floor",
    ]


@pytest.mark.parametrize(
    ("text", "plain"),
    [
        ("It updates each other row.", "every other"),
        ("It runs one time each day.", "once"),
        ("A person saved the look.", "style"),
        ("A receiver hears the tag.", "scanner"),
        ("Two robovacs clean.", "vacuum"),
        ("A door is a building element.", "floor component"),
        ("A tag is no person.", "is not a"),
        ("It pauses the vacuum in a clean.", "during"),
        ("The engine computes it at each read.", "during"),
        ("A period in which it slept.", "when"),
        ("It calls two times at most.", "twice"),
        ("It reads the list each 10s.", "every"),
        ("The switch works while no person is there.", "nobody"),
        ("Its place is the one of the object.", "that of"),
        ("The entity reads the other way round.", "around"),
        ("The row is deleted with no word.", "silently"),
        ("It shows the name of then.", "the name that it had"),
    ],
)
def test_a_phrase_that_stops_a_reader_is_a_finding(found, text, plain) -> None:
    hits = found(**{"01_HOUSE": ONE + f"\n{text}\n"})
    assert len(hits) == 1
    assert hits[0].startswith(f"docs/01_HOUSE.md:15: write `{plain}` and not `")


def test_a_table_of_the_second_script_is_a_name_too(found, tmp_path) -> None:
    for path, table in ((check.SCHEMA, "room"), (check.CAPTURE, "capture")):
        script = tmp_path / path
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, name TEXT);\n", encoding="utf-8")
    assert found(**{"01_HOUSE": ONE + "\n`room.name`, `capture.name` and `capture.title`\n"}) == [
        "docs/01_HOUSE.md:15: the database has no capture.title"
    ]


def test_a_hard_phrase_in_a_comment_of_the_script_is_a_finding(found, tmp_path) -> None:
    script = tmp_path / check.SCHEMA
    script.parent.mkdir(parents=True)
    script.write_text("-- A room. It is no area.\nCREATE TABLE room (id INTEGER PRIMARY KEY);\n", encoding="utf-8")
    assert found(**{"01_HOUSE": ONE}) == ["schema.sql:1: write `is not a` and not `is no area`"]


def test_the_sections_of_the_tables_are_the_parts_of_the_script(found, tmp_path) -> None:
    script = tmp_path / check.SCHEMA
    script.parent.mkdir(parents=True)
    script.write_text(
        "-- ===== 1. The house\nCREATE TABLE room (id INTEGER PRIMARY KEY);\nCREATE TABLE floor (id INTEGER PRIMARY KEY);\n"
        "-- ===== 2. The garden\nCREATE TABLE shed (id INTEGER PRIMARY KEY);\n",
        encoding="utf-8",
    )
    page = "# 1. The data\n\n## 1.1 The tables\n\n### 1.1.1 The house\n\n| What | Tables |\n|---|---|\n| All | {} |\n\n### 1.1.2 {}\n\n| What | Tables |\n|---|---|\n| All | {} |\n\n## 1.2 The rest\n"
    (tmp_path / "docs").mkdir()
    cases = {
        ("`room`, `floor`", "The garden", "`shed`"): [],
        ("`room`", "The garden", "`floor`, `shed`"): [
            "docs/01_DATA.md:5: floor is in the part `The house` of the script",
            "docs/01_DATA.md:11: floor is not in the part `The garden` of the script",
        ],
        ("`room`, `floor`", "The yard", "`shed`"): [
            "docs/01_DATA.md:3: the sections are not the parts of the script: The house, The garden",
            "docs/01_DATA.md:11: shed is not in the part `The yard` of the script",
        ],
    }
    for values, wanted in cases.items():
        (tmp_path / "docs" / "01_DATA.md").write_text(page.format(*values), encoding="utf-8")
        assert check.findings(tmp_path) == wanted


def test_the_plain_sense_of_the_same_words_is_no_finding(found) -> None:
    text = "Two rooms are in use at one time. There is no area. It is no longer here. They tell each other. The screens look the same."
    assert found(**{"01_HOUSE": ONE + f"\n{text}\n"}) == []


def test_two_documents_with_one_number_and_a_file_with_no_number_are_findings(found) -> None:
    assert found(**{"01_HOUSE": ONE, "01_HOME": ONE, "NOTES": "# Notes\n"}) == [
        "docs/01_HOUSE.md: 01_HOME.md has the same number",
        "docs/NOTES.md: a design document has a name such as 01_ARCHITECTURE.md",
    ]


def test_a_folder_with_no_document_is_a_finding(found) -> None:
    assert found() == ["docs/: the tool found no document to check"]


def test_a_dead_link_of_the_plan_and_of_the_readme_is_a_finding(found) -> None:
    assert found(
        **{
            "01_HOUSE": ONE,
            "CONVERSION_PLAN": "[1.9](./docs/01_HOUSE.md#1.9%20The%20attic)\n",
            "README": "[plan](./PLAN.md)\n",
        }
    ) == [
        "CONVERSION_PLAN.md:1: no such header: ./docs/01_HOUSE.md#1.9%20The%20attic",
        "README.md:1: no such file: ./PLAN.md",
    ]
