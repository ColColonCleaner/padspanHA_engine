#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Give the object that a moved module takes in place of Home Assistant its engine name (CONVERSION_PLAN.md, section 7).

    python tools/conversion/hass_to_engine.py FILE ...           print each line that would change, and change nothing
    python tools/conversion/hass_to_engine.py --apply FILE ...   write the files

A legacy module calls the Home Assistant object `hass`: as a parameter, as the
attribute `self.hass`, and as a keyword of a call. In the engine package the
object is an `Engine` (padspan_engine/context.py), and its name is `engine`.
The engine gives the legacy names for what it can give, such as `data`,
`states` and `async_add_executor_job`, so a line keeps its shape and only the
object's name changes.

The tool changes each name token `hass` of the code into `engine`. It reads
the file as tokens, so a comment, a docstring and any other text stay as they
are. It refuses a file that already uses the name `engine`, because the two
names would then be one. It also names each line that still reads something
that the engine does not give, so a person changes that line by hand.

The type of the object changes with its name: each name token `HomeAssistant`
becomes `Engine`, and the line `from homeassistant.core import HomeAssistant`
becomes `from .context import Engine`. The tool names each other line that
imports from `homeassistant`, because the engine imports no such module.

It also names each text that is the word `hass` alone, because a line such as
`getattr(self, "hass", None)` reads the attribute by that text, and it would
get None with no error after the rename.
"""
from __future__ import annotations

import argparse
import io
import sys
import tokenize
from pathlib import Path

OLD, NEW = "hass", "engine"
# A class that keeps the object under a private name, `self._hass`, keeps it as `self._engine`.
OLD_PRIVATE, NEW_PRIVATE = "_hass", "_engine"
OLD_TYPE, NEW_TYPE = "HomeAssistant", "Engine"
TYPE_IMPORT, ENGINE_IMPORT = "from homeassistant.core import HomeAssistant", "from .context import Engine"
# What an Engine gives under the legacy name (padspan_engine/context.py). Another attribute needs a change by hand.
GIVEN = {"data", "states", "areas", "floors", "devices", "entities", "config_entries", "bus", "async_add_executor_job", "async_create_task", "async_create_background_task", "loop"}


class Refused(ValueError):
    """A file that the tool cannot change."""


def rename(source: str) -> tuple[str, list[int], list[tuple[int, str]]]:
    """The new text, the number of each line that changed, and each line that reads what the engine does not give."""
    tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    for taken in (NEW, NEW_PRIVATE, NEW_TYPE):
        if any(tok.type == tokenize.NAME and tok.string == taken for tok in tokens):
            raise Refused(f"the file already uses the name {taken}")
    lines = source.splitlines(keepends=True)
    changed: dict[int, list[tuple[int, str, str]]] = {}
    by_hand: list[tuple[int, str]] = []
    for index, tok in enumerate(tokens):
        if tok.type == tokenize.STRING and tok.string.strip("\"'") in (OLD, OLD_PRIVATE) and tok.string[:1] in "\"'":
            # `getattr(self, "hass", None)` reads the attribute by a text, and it gives None for a name that is gone.
            name = tok.string.strip("\"'")
            new_name = NEW if name == OLD else NEW_PRIVATE
            by_hand.append((tok.start[0], f'the text "{name}" may name the attribute, which is `{new_name}` now'))
            continue
        if tok.type != tokenize.NAME or tok.string not in (OLD, OLD_PRIVATE, OLD_TYPE):
            continue
        new = {OLD: NEW, OLD_PRIVATE: NEW_PRIVATE, OLD_TYPE: NEW_TYPE}[tok.string]
        changed.setdefault(tok.start[0], []).append((tok.start[1], tok.string, new))
        after = tokens[index + 1:index + 3]
        if (tok.string in (OLD, OLD_PRIVATE) and len(after) == 2 and after[0].string == "." and after[1].type == tokenize.NAME
                and after[1].string not in GIVEN):
            by_hand.append((tok.start[0], f"{new}.{after[1].string} is nothing that an Engine gives"))
    for number, places in changed.items():
        line = lines[number - 1]
        if line.strip() == TYPE_IMPORT:
            lines[number - 1] = line.replace(TYPE_IMPORT, ENGINE_IMPORT)
            continue
        for column, old, new in sorted(places, reverse=True):
            line = line[:column] + new + line[column + len(old):]
        lines[number - 1] = line
    for number, line in enumerate(lines, start=1):
        words = line.split()
        if len(words) > 1 and words[0] in ("from", "import") and words[1].split(".")[0] == "homeassistant":
            by_hand.append((number, f"an import from {words[1]}, and the engine imports no such module"))
            changed.setdefault(number, [])
    return "".join(lines), sorted(n for n, places in changed.items() if places), sorted(by_hand)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write the files")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args(argv)
    failed = 0
    for path in args.files:
        try:
            text, changed, by_hand = rename(path.read_text(encoding="utf-8"))
        except (Refused, tokenize.TokenError, SyntaxError) as err:
            print(f"REFUSED {path}: {err}")
            failed += 1
            continue
        print(f"{'CHANGED' if args.apply else 'WOULD CHANGE'} {path}: {len(changed)} lines")
        for number, what in by_hand:
            print(f"    BY HAND line {number}: {what}")
        if args.apply and changed:
            path.write_text(text, encoding="utf-8", newline="\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
