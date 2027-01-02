# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The stores before the last correction of each floorplan, for an act that a person can undo (docs/07_UPGRADE.md, 7.5.2).

The pre-engine version kept a copy of each record that a correction changed. This module puts the copies back, and
`upgrade_acts.py` creates the act from the result.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Mapping
from typing import Any

from .upgrade_acts import PastAct, copy_of, with_data
from .upgrade_files import StoreFiles
from .upgrade_readers import as_dict, as_list, dict_of, time_ms
from .upgrade_run import Run

MODEL = "padspan_ha.model"
STORES = {"maps": "maps", "fabric": "fabric", "zones": "subzones", "house3d": "house3d", "cal": "calibration"}
# The value of a record that did not exist.
GONE = object()


def past_acts(run: Run) -> Iterator[PastAct]:
    """One act for each correction."""
    corrections = as_dict(run.stores.data("model"), "scan_corrections")
    for key in sorted(corrections):
        correction = dict_of(corrections[key])
        yield PastAct(
            "floorplan_correction",
            time_ms(correction.get("at")) or run.now_ms,
            (MODEL, "floorplan", "correction_cannot_be_undone", key),
            _stores_before(run.stores, key, correction),
        )


def _stores_before(stores: StoreFiles, key: str, correction: Mapping[str, Any]) -> StoreFiles | None:
    """The stores again, with each record as it was. A record that changed since then stays. None: somebody moved the
    floorplan since then, and the old version could not undo such a correction either."""
    data = copy_of(stores, (*STORES.values(), "model"))
    placements = as_dict(data["model"], "map_transforms")
    for name, stored in as_dict(correction, "placements").items():
        placement = dict_of(stored)
        floorplan = key if name == "plan" else name.partition(":")[2] or str(correction.get("scan_id"))
        if _fingerprint(placements.get(floorplan, GONE)) != placement.get("after"):
            if name == "plan":
                return None
        elif isinstance(placement.get("before"), dict):
            placements[floorplan] = placement["before"]
        else:
            del placements[floorplan]
    if "plan" not in as_dict(correction, "placements"):
        return None
    for item in map(dict_of, as_list(correction, "items")):
        store, path = STORES.get(str(item.get("store"))), as_list(item, "path")
        holder, step = _find(data[store], path) if store else (None, None)
        if holder is None or _fingerprint(holder[step]) != item.get("after"):
            continue
        old = as_list(item, "before")
        if old:
            holder[step] = old[0]
        else:
            del holder[step]
    return with_data(stores, data)


def _find(data: Any, path: list[Any]) -> tuple[Any, Any]:
    """The object or the list that holds a record, and the record's key in it. A step such as `{"id": "a"}` is the entry with
    that id in a list. None twice: the record does not exist."""
    holder: Any = None
    step: Any = None
    for part in path:
        if holder is not None:
            data = holder[step]
        if isinstance(part, dict):
            entries = data if isinstance(data, list) else []
            step = next((at for at, entry in enumerate(entries) if dict_of(entry).get("id") == part.get("id")), None)
        else:
            step = part if isinstance(data, dict) and isinstance(part, str) and part in data else None
        if step is None:
            return None, None
        holder = data
    return holder, step


def _fingerprint(record: Any) -> str:
    """The text by which the old version knew whether a record changed since the correction."""
    if record is GONE:
        return hashlib.sha256(b"null").hexdigest()[:20] + "-"
    if isinstance(record, dict):
        record = {name: value for name, value in record.items() if name != "size_note_hidden"}
    return hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()[:20]
