# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The list of what the upgrade omitted or changed (docs/07_UPGRADE.md, 7.3.6), for the table `upgrade_note`."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class Note:
    """One record that the upgrade omitted or changed. `note_type` names the sentence that a person reads."""

    store: str
    record_type: str
    note_type: str
    key: str | None
    name: str | None
    old_value: str | None
    new_value: str | None


@dataclass(slots=True)
class Notes:
    """The notes of one upgrade, in their order."""

    found: list[Note] = field(default_factory=list)

    def add(
        self,
        store: str,
        record_type: str,
        note_type: str,
        key: str | None = None,
        *,
        name: str | None = None,
        old_value: Any = None,
        new_value: Any = None,
    ) -> None:
        """Adds one note about a record of a store file."""
        self.found.append(
            Note(store, record_type, note_type, key or None, name or None, _text(old_value), _text(new_value))
        )


def _text(value: Any) -> str | None:
    """A value as a person reads it. An empty one is no value."""
    if value is None or value == "":
        return None
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
