# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Reads a reference set's script, and feeds it into the engine's ingest (CONVERSION_PLAN.md, section 13).

`tools/capture.py` describes a script's lines. `replay_feed` makes an engine
feed with the scenario's settings, applies each line in its order, and gives
the feed's snapshot at each poll as one line of JSON, in the form of the set's
file `feed.jsonl`. The engine's snapshot equals the legacy feed's snapshot
when the two lines hold the same text.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator

from padspan_engine import bluetooth_live
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.ingest import Ingest

SCRIPT_VERSION = 2


class ScriptError(ValueError):
    """A script that this reader cannot replay."""


def read_script(path: Path) -> Iterator[tuple[str, dict[str, Any]]]:
    """Each line of a script after its first, as its kind and its object."""
    with path.open(encoding="utf-8") as lines:
        first = json.loads(next(lines))
        if first.get("script") != SCRIPT_VERSION:
            raise ScriptError(f"{path} has the script format {first.get('script')}, and this reader takes {SCRIPT_VERSION}")
        for number, text in enumerate(lines, start=2):
            line = json.loads(text)
            if len(line) != 1 or next(iter(line)) not in ("batch", "input", "tick"):
                raise ScriptError(f"{path} line {number}: no batch, no input and no tick")
            kind = next(iter(line))
            yield kind, line[kind]


def as_line(snapshot: Any) -> str:
    """A value as the reference harness writes it: one line of JSON with the key order kept."""
    return json.dumps(snapshot, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def make_feed(settings: dict[str, Any], data_dir: Path) -> tuple[Engine, Ingest]:
    """An engine feed with these settings and no stored data."""
    engine = Engine(database=sqlite3.connect(":memory:"), data_dir=data_dir)
    engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data=dict(settings))}
    return engine, Ingest(bluetooth_live.BluetoothLive(engine))


def replay_feed(folder: Path, data_dir: Path) -> Iterator[str]:
    """The engine feed's snapshot at each poll of the set in `folder`, as a line."""
    inputs = json.loads((folder / "inputs.json").read_text(encoding="utf-8"))
    engine, ingest = make_feed(inputs["settings"], data_dir)
    try:
        for kind, value in read_script(folder / "script.jsonl"):
            if kind == "batch":
                ingest.apply(messages.from_dict(messages.Batch, value))
            elif kind == "input":
                message = messages.from_dict(messages.Input, value)
                if message.kind != "receivers":
                    raise ScriptError(f"the script holds an input of the kind {message.kind}, and this reader takes receivers alone")
                ingest.receivers(message.data)
            else:
                yield as_line(ingest.tick(**value))
    finally:
        engine.database.close()
