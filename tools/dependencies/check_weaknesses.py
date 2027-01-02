#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Ask PyPI whether a pinned package has a known weakness.

    python tools/dependencies/check_weaknesses.py          check requirements_test.txt
    python tools/dependencies/check_weaknesses.py FILE     check another file with pins

The tool sends the name and the version of each package to pypi.org, and it
installs nothing. PyPI's answer names the entries in the Python Packaging
Advisory Database, which `pip-audit` reads too. The tool prints one line for
each weakness and for each line that is no pin, and it exits with 1 when it has
one. It exits with 2 when PyPI gives no answer, because nothing is known then.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PIN = re.compile(r"([A-Za-z0-9._-]+)(?:\[[^\]]*\])?==([A-Za-z0-9.!+_-]+)")


def pins(text: str) -> Iterator[tuple[str, str | None]]:
    """Each package with its version. A line with no exact version gives the line and None."""
    for raw in text.splitlines():
        line = raw.partition("#")[0].strip()
        if line:
            found = PIN.fullmatch(line.partition(";")[0].strip())
            yield (found[1], found[2]) if found else (line, None)


def ask_pypi(name: str, version: str) -> dict[str, Any]:
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=60) as answer:
        return dict(json.load(answer))


def findings(text: str, ask: Callable[[str, str], dict[str, Any]]) -> list[str]:
    """One line for each weakness of a pinned version. An entry that PyPI withdrew is not one."""
    found = []
    for name, version in pins(text):
        if version is None:
            found.append(f"{name}: not a pin such as `name==1.2.3`, so nothing can be checked")
            continue
        for entry in ask(name, version).get("vulnerabilities") or []:
            if not entry.get("withdrawn"):
                fixed = ", ".join(entry.get("fixed_in") or []) or "no version"
                summary = entry.get("summary") or str(entry.get("details") or "").partition("\n")[0][:200]
                found.append(f"{name} {version}: {entry.get('id')}, fixed in {fixed}: {summary}")
    return found


def main(arguments: list[str]) -> int:
    path = Path(arguments[0]) if arguments else ROOT / "requirements_test.txt"
    text = path.read_text(encoding="utf-8")
    try:
        found = findings(text, ask_pypi)
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        print(f"NO ANSWER from pypi.org: {error}")
        return 2
    for line in found:
        print(line)
    print(f"{'FAIL' if found else 'PASS'}: {len(list(pins(text)))} packages, {len(found)} findings")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
