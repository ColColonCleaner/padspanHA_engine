# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Two beacons that send one iBeacon identity (Projects T0389).

Factory-default beacons, such as two BlueCharm fobs, share their UUID, major and minor. snapshot_builder.py splits the
identity into one object for each address. A placed beacon on the shared key then had no live address of its own and kept
its last reading: the Calibration card read `Seen: 24m ago` and away, while its receiver chips, read from the live
advertisements, read seconds. Now each child names its parent's label with its address after it, and carries
`split_from`, and the card reads the newest child while the shared key's own object is not live.
"""

from __future__ import annotations

from pathlib import Path

from tests.product_source import module_text

_ROOT = Path(__file__).resolve().parents[1]
_CC = _ROOT / "custom_components" / "padspan_ha"
_WWW = _CC / "www" / "padspan-ha"


def _text(p: Path) -> str:
    return p.read_text(encoding="utf-8").replace("\r\n", "\n")


def test_a_split_child_carries_its_parent_and_its_parents_name() -> None:
    sb = module_text("snapshot_builder.py")
    assert 'obj_ib["split_from"] = g["_split_from"]' in sb
    # The parent's saved label names the child, and the address after it keeps each child unique.
    assert '_pe = _obj_store_c.get(g["_split_from"])' in sb
    assert "or _parent_label or _ib_ble_name" in sb
    assert '_default_name = f"{_default_name} ({_mac_short})"' in sb
    # A label of the child's own key still wins.
    assert 'name": _ib_label or _default_name' in sb


def test_the_placed_beacon_card_reads_the_newest_child_while_its_own_object_is_not_live() -> None:
    cal = _text(_WWW / "views" / "calibration.js")
    assert "const kids = (snap2?.objects?.list || []).filter(o => o.split_from && o.split_from === bk.key);" in cal
    assert "const staleBase = !obj0 || obj0.away || !(Number(obj0.age_s) <= 60);" in cal
    card = cal[cal.index("const staleBase ="):cal.index("// Per-radio RSSI data")]
    for field in ("age_s: kid.age_s", "rssi: kid.rssi", "room: kid.room", "sources: kid.sources"):
        assert field in card, field
    # The receiver chips look up the child's address, so the chips and the Seen line read the same beacon.
    assert "address: (kid.all_addresses || [])[0] || kid.address" in card
    assert 'sharedBadge.textContent = t("Shared by {n} beacons", { n: kids.length });' in cal
    for lang in ("de", "fr", "nl"):
        words = _text(_WWW / "i18n" / lang / "beacon.json")
        assert '"Shared by {n} beacons"' in words and '"These beacons send the same iBeacon identity: {names}. Each has its own object."' in words
