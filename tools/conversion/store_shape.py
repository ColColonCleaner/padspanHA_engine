#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Print the shape of a legacy store file: each path with its types, and no value.

    python tools/conversion/store_shape.py FILE [FILE ...]
    python tools/conversion/store_shape.py --skip padspan_ha.settings FOLDER

The storage schema and each synthetic store file need the shape of a real
store, and a real store holds addresses, names and room names. This tool
reads a store and prints only its structure:

    data.points[].scanner_readings[].mean_rssi: float (812)
    data.devices.{}.label: null, str (40)

- `[]` stands for each item of a list.
- `{}` stands for each key of an object whose keys are data, such as an
  address or a room. The tool takes the keys as data when the object has at
  least MIN_DATA_KEYS keys and its values have one common shape, or when most
  of its keys hold a digit, a colon, a space or a capital letter.
- The number is how many values the path has in the file.

The tool prints no value. A key of a small object is printed as it is, so
the output of a real store can still hold a name, and it stays private. A
folder is read file by file, and `--skip` leaves out each file whose name
holds the given text, such as a store of sign-in data.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

MIN_DATA_KEYS = 5
DATA_KEY = re.compile(r"[0-9:\sA-Z]")
SAME_SHAPE = 0.5


def _type(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    return {int: "int", float: "float", str: "str", list: "list", dict: "object"}[type(value)]


def keys_are_data(obj: dict) -> bool:
    """True when the keys of an object are data and no names from the code."""
    if len(obj) < MIN_DATA_KEYS:
        return False
    values = list(obj.values())
    if all(isinstance(v, dict) for v in values):
        first = set(values[0])
        alike = [v for v in values if (len(first & set(v)) / len(first | set(v)) if first | set(v) else 1.0) >= SAME_SHAPE]
        if len(alike) == len(values):
            return True
    return sum(1 for key in obj if DATA_KEY.search(key)) * 2 >= len(obj)


def walk(value: object, path: str, found: dict[str, dict[str, int]]) -> None:
    """Adds each path under `value` to `found`, with the count of each type that the path holds."""
    counts = found.setdefault(path, {})
    kind = _type(value)
    counts[kind] = counts.get(kind, 0) + 1
    if isinstance(value, dict):
        collapse = keys_are_data(value)
        for key, item in value.items():
            walk(item, f"{path}.{{}}" if collapse else f"{path}.{key}", found)
    elif isinstance(value, list):
        for item in value:
            walk(item, f"{path}[]", found)


def shape_lines(document: object, root: str = "") -> list[str]:
    """One line for each path: its types in order, and how many values it has."""
    found: dict[str, dict[str, int]] = {}
    walk(document, root, found)
    lines = []
    for path in sorted(found):
        counts = found[path]
        lines.append(f"{path.lstrip('.') or '(root)'}: {', '.join(sorted(counts))} ({sum(counts.values())})")
    return lines


def files_of(paths: list[Path], skip: list[str]) -> list[Path]:
    out: list[Path] = []
    for path in paths:
        out += sorted(p for p in path.iterdir() if p.is_file()) if path.is_dir() else [path]
    return [p for p in out if not any(text in p.name for text in skip)]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--skip", action="append", default=[], help="leave out each file whose name holds this text")
    args = parser.parse_args(argv)
    failed = 0
    for path in files_of(args.paths, args.skip):
        print(f"== {path.name}: {path.stat().st_size} bytes")
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as err:
            print(f"  not read: {type(err).__name__}")
            failed += 1
            continue
        for line in shape_lines(document):
            print(f"  {line}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
