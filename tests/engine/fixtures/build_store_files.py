# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Builds one synthetic store file for each engine store that the upgrade fixture lacks.

The legacy store code of a worktree at the starting commit writes each file, on
made-up data, through a stand-in for Home Assistant's Store class. The clock is
fixed, so a second run writes the same bytes.

    git worktree add --detach ../starting-commit 9c6fc55a6
    python tests/engine/fixtures/build_store_files.py
    python tests/engine/fixtures/build_store_files.py --check

`--check` writes nothing. It exits 1 when a file in the output folder differs
from what the legacy code writes now. tools/conversion/checks.json runs it.
`--worktree` names another checkout than the one that tools/conversion/legacy.py
finds.

Every name, address and identifier here is made up.
"""
from __future__ import annotations

import argparse
import asyncio
import importlib
import importlib.util
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

OUT = Path(__file__).resolve().parent / "stores"
CLOCK = 1_767_614_400.0   # 2026-01-05 12:00:00 UTC
CLOCK_ISO = "2026-01-05T12:00:00+00:00"
LEGACY = "custom_components.padspan_ha"

KITCHEN, HALL, ATTIC = "scanner_example_kitchen", "scanner_example_hall", "scanner_example_attic"
AREA = {KITCHEN: "Kitchen", HALL: "Hall", ATTIC: "Attic"}
FLOOR = {KITCHEN: "ground", HALL: "ground", ATTIC: "upper"}
TAG, PHONE, KEYS, BEACON_A, BEACON_B, PASSER = (f"02:00:00:5A:5A:{n:02X}" for n in range(1, 7))
BEACON_ID = "ibeacon:5e5e5e5e-0000-4000-8000-000000000001:1:2"


class RecordingStore:
    """Stands in for homeassistant.helpers.storage.Store, and keeps each save in the form of a store file."""

    saved: dict[str, dict[str, Any]] = {}
    waiting: list["RecordingStore"] = []

    def __init__(self, hass: Any, version: int, key: str, *args: Any, minor_version: int = 1, **kwargs: Any) -> None:
        self.version, self.minor_version, self.key = version, minor_version, key
        self._delayed: Callable[[], Any] | None = None

    async def async_load(self) -> Any:
        return None

    async def async_save(self, data: Any) -> None:
        document = {"version": self.version, "minor_version": self.minor_version, "key": self.key, "data": data}
        RecordingStore.saved[self.key] = json.loads(json.dumps(document))

    def async_delay_save(self, data_func: Callable[[], Any], delay: float = 0) -> None:
        self._delayed = data_func
        if self not in RecordingStore.waiting:
            RecordingStore.waiting.append(self)

    @classmethod
    async def flush(cls) -> None:
        """Runs each delayed save, as Home Assistant does at its stop."""
        for store in cls.waiting:
            if store._delayed is not None:
                await store.async_save(store._delayed())
        cls.waiting.clear()


def found_worktree() -> Path:
    """The worktree of the starting commit, as each tool of the conversion finds it."""
    script = Path(__file__).resolve().parents[3] / "tools" / "conversion" / "legacy.py"
    spec = importlib.util.spec_from_file_location("conversion_legacy", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.root()


def load_legacy(worktree: Path) -> Callable[[str], Any]:
    """Puts the worktree first on the import path and installs its test stubs for the homeassistant package."""
    sys.path.insert(0, str(worktree))
    importlib.import_module("tests.conftest")
    sys.modules["homeassistant.helpers.storage"].Store = RecordingStore
    time.time = lambda: CLOCK

    def legacy(module: str) -> Any:
        loaded = importlib.import_module(f"{LEGACY}.{module}")
        if Path(loaded.__file__).resolve().is_relative_to(worktree.resolve()) is False:
            raise SystemExit(f"{module} did not load from the worktree: {loaded.__file__}")
        if hasattr(loaded, "Store"):
            loaded.Store = RecordingStore
        return loaded

    return legacy


async def build(legacy: Callable[[str], Any]) -> dict[str, dict[str, Any]]:
    hass = SimpleNamespace(data={}, loop=None)
    const = legacy("const")

    adaptive_store = legacy("adaptive_store")
    adaptive_store._now_iso = lambda: CLOCK_ISO
    adaptive = adaptive_store.AdaptiveStore(hass)
    for step in range(12):
        adaptive.observe("Kitchen", "ground", {KITCHEN: -52.0 - step % 3, HALL: -68.0 + step % 2, ATTIC: -81.0}, AREA, FLOOR)
    for step in range(6):
        adaptive.observe("Attic", "upper", {KITCHEN: -79.0, HALL: -74.0 - step % 2, ATTIC: -49.5}, AREA, FLOOR)
    for _ in range(3):
        adaptive.record_transition("Kitchen", "Hall")
    adaptive.record_transition("Hall", "Attic")
    adaptive.record_bounce("Kitchen", "Hall")
    for dwell_s in (42.5, 38.0):
        adaptive.record_floor_transition("ground", "upper", dwell_s)
    await adaptive.async_save_periodic()

    forensics = legacy("forensics_store").ForensicsStore(hass)
    first = [{"address": TAG, "rssi": -60, "name": "Example Tag", "source": KITCHEN, "age_s": 3},
             {"address": TAG, "rssi": -72, "source": HALL, "age_s": 5},
             {"address": PASSER, "rssi": -88, "source": ATTIC, "age_s": 10}]
    forensics.record_sightings(first, now=CLOCK - 7200)
    forensics.record_sightings([{"address": TAG, "rssi": -55, "source": ATTIC, "age_s": 2}], now=CLOCK - 7140)
    forensics.record_sightings([{"address": TAG, "rssi": -64, "source": HALL, "age_s": 1}], now=CLOCK - 600)
    forensics.prune(14, now=CLOCK)
    await forensics.async_save_if_due(now=CLOCK, force=True)

    truth = legacy("location_truth_store").LocationTruthStore(hass)
    truth.data = {"days": {
        "2026-01-03": {"dock": {"n": 1, "floor": 1, "room_n": 1, "room": 1, "m": 0.4, "rooms": {"Hall": [1, 1, 1]}},
                       "spots": {"n": 6, "floor": 6, "room_n": 6, "room": 5, "m": 1.1, "rooms": {"Kitchen": [3, 3, 4], "Attic": [2, 3, 2]}}},
        "2026-01-04": {"clean": {"n": 9, "floor": 8, "room_n": 7, "room": 6, "m": 0.9, "rooms": {"Kitchen": [4, 4, 5], "Hall": [2, 3, 2]}}},
    }}
    await truth.store.async_save(truth.data)

    lost = legacy("lost_and_found_store").LostAndFoundStore(hass)
    await lost.record(KEYS, "Kitchen", label="Example Keys", padspan_id="ps_example_keys", seen_at=CLOCK - 3600)
    await lost.record(f"{BEACON_ID}:{BEACON_A}", "Hall", seen_at=CLOCK - 3 * 86400)
    await lost.record(PASSER, "Attic", identified=False)

    shared_beacons = legacy("shared_beacons")
    shared = await shared_beacons.async_shared_beacons(hass)
    shared.data = {"ids": {BEACON_ID: {"why": "named as two things", "since": CLOCK - 86400, "heir": BEACON_A, "lasted": "",
                                       "macs": {BEACON_A: CLOCK - 60, BEACON_B: CLOCK - 120}}}}
    shared_beacons._save(hass, shared)

    findmy = legacy("findmy").FindMyBridge({"tags": {
        TAG: {"addr": "02:00:00:5A:5A:11", "type": 1, "rssi": -63, "last_ts": CLOCK - 30, "past": [TAG, "02:00:00:5A:5A:10"],
              "refused": [], "linked_ts": CLOCK - 900},
        KEYS: {"addr": KEYS, "type": 2, "rssi": -71, "last_ts": CLOCK - 4000, "past": []},
    }})
    await RecordingStore(hass, 1, const.FINDMY_STORE_KEY).async_save(findmy.to_state())

    links = legacy("label_follow").LabelLinks({
        "links": {PHONE: {"path": [{"a": "02:00:00:5A:5A:21", "by": "evidence", "ts": CLOCK - 5000},
                                   {"a": "02:00:00:5A:5A:22", "by": "you", "ts": CLOCK - 800}]}},
        "asks": {TAG: {"a": "02:00:00:5A:5A:23", "why": "place", "ts": CLOCK - 100}},
        "refused": {TAG: ["02:00:00:5A:5A:24"]},
        "quiet": {KEYS: CLOCK + 3600},
        "moves": {PHONE: 2, TAG: 1},
        "hint_off": [PHONE],
        "undone": {KEYS: {"a": "02:00:00:5A:5A:25", "ts": CLOCK - 9000}},
    })
    await RecordingStore(hass, 1, const.LABEL_LINKS_STORE_KEY).async_save(links.to_state())

    bluetooth_live = legacy("bluetooth_live")
    radio = bluetooth_live.BluetoothLive.__new__(bluetooth_live.BluetoothLive)
    radio.hass, radio._address_types, radio._public = hass, {}, {}
    radio._public_store = RecordingStore(hass, 1, const.PUBLIC_ADDRESSES_STORE_KEY)
    for address in (BEACON_A, BEACON_B, KEYS):
        radio._note_address_type(address, "public")
    radio._note_address_type(PASSER, "random")

    await RecordingStore.flush()
    return dict(sorted(RecordingStore.saved.items()))


def file_bytes(document: dict[str, Any]) -> bytes:
    return (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--worktree", type=Path, help="a checkout of the starting commit")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--check", action="store_true", help="compare with the files in --out, and write nothing")
    args = parser.parse_args(argv)
    worktree = args.worktree or found_worktree()
    if not (worktree / "custom_components" / "padspan_ha" / "const.py").is_file():
        print(f"{worktree} holds no legacy integration", file=sys.stderr)
        return 2
    documents = asyncio.run(build(load_legacy(worktree.resolve())))
    differs = []
    for name, document in documents.items():
        path = args.out / name
        if args.check:
            if not path.is_file() or path.read_bytes() != file_bytes(document):
                differs.append(name)
        else:
            args.out.mkdir(parents=True, exist_ok=True)
            path.write_bytes(file_bytes(document))
    extra = sorted(p.name for p in args.out.iterdir() if p.is_file() and p.name not in documents) if args.out.is_dir() else []
    if args.check and (differs or extra):
        print(f"differs: {differs}, and no legacy code writes: {extra}", file=sys.stderr)
        return 1
    print(f"{'checked' if args.check else 'wrote'} {len(documents)} store files: {', '.join(documents)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
