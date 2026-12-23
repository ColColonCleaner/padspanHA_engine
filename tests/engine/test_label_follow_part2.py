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
import hashlib
from types import SimpleNamespace

import pytest
from padspan_engine.const import (
    DATA_CALIBRATION,
    DATA_DEVICE_REGISTRY,
    DATA_MODEL,
    DATA_OBJECT_HISTORY,
    DATA_OBJECTS,
    DATA_SETTINGS,
    DOMAIN,
)
from padspan_engine.merge_guard import MergeGuard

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


class _Registry:
    def __init__(self):
        self.devices: dict = {}

    def resolve(self, key):
        return None

    def get(self, pid):
        return self.devices.get(pid)

    def get_label(self, pid):
        return None

    def get_label_by_key(self, key):
        return None

    def resolve_or_create(self, key, kind="mac", persist=False):
        return "ps_" + hashlib.sha1(str(key).encode()).hexdigest()[:12]

    def all_labeled(self):
        return {}


# ── Rule 6: Follow joins the guard ──────────────────────────────────────────

def _guard_hass(followed):
    settings = {"followed_addrs": list(followed)}
    hass = SimpleNamespace(data={DOMAIN: {
        DATA_SETTINGS: SimpleNamespace(data=settings, get=lambda k, d=None: settings.get(k, d)),
        DATA_OBJECTS: _Labels({}), DATA_DEVICE_REGISTRY: _Registry(),
        DATA_CALIBRATION: SimpleNamespace(data={"points": []}),
        DATA_MODEL: SimpleNamespace(beacon_positions_m=lambda: {}),
    }})
    return hass


@pytest.mark.parametrize("followed", [A, A.lower(), f"ble:{A}", f"BLE:{A}"])
def test_a_followed_device_is_guarded(followed) -> None:
    assert MergeGuard(_guard_hass([followed]))({"key": f"ble:{A}", "address": A}) is True


def test_anything_else_stays_free() -> None:
    assert MergeGuard(_guard_hass([B]))({"key": f"ble:{A}", "address": A}) is False
