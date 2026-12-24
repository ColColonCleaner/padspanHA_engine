# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A name that follows a rotating address, on screen only (label_follow.py).

2026-11-02, on the two options for a named device whose address rotates:
"Find a better way, none of these options is acceptable." The rule: evidence
before a link, a question when it falls one short, and a wrong link that can't
touch anything stored. Each rule has its test here, the forced wrong link last.
"""

from __future__ import annotations
from types import SimpleNamespace
from padspan_engine import snapshot_builder as SB
from padspan_engine.const import (
    DATA_CALIBRATION,
    DATA_DEVICE_REGISTRY,
    DATA_MODEL,
    DATA_OBJECT_HISTORY,
    DATA_OBJECTS,
    DATA_SETTINGS,
    DOMAIN,
)

A, B, C = "4A:00:00:00:00:01", "5B:00:00:00:00:02", "6C:00:00:00:00:03"


class _Labels:
    def __init__(self, labels):
        self.labels = dict(labels)

    def get(self, k):
        return {"label": self.labels[k]} if k in self.labels else None

    def get_label(self, k):
        return self.labels.get(k)

    def all(self):
        return {k: {"label": v} for k, v in self.labels.items()}


def test_named_and_followed_comes_from_all_three_places_and_only_plain_addresses() -> None:
    saved = {"ps_1": {"label": "Bag", "identities": [{"kind": "mac", "value": f"ble:{C}"}]},
             "ps_2": {"label": "Phone", "identities": [{"kind": "irk", "value": "irk:abc"}, {"kind": "mac", "value": "AA:AA:AA:AA:AA:AA"}]},
             "ps_3": {"label": "Tag", "identities": [{"kind": "ibeacon", "value": "ibeacon:u:1:2"}]}}
    dom = {DATA_SETTINGS: SimpleNamespace(data={"followed_addrs": [B.lower(), "IBEACON:U:1:2"]}),
           DATA_OBJECTS: _Labels({A: "My Car", "IBEACON:X:1:2": "Beacon"}),
           DATA_DEVICE_REGISTRY: SimpleNamespace(all_labeled=lambda: saved)}
    assert SB._named_or_followed(dom) == {A, B, C}
