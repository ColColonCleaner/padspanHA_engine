"""A receiver beacon is one device, whatever addresses it sends from.

A receiver beacon's key carries its receiver's own Bluetooth address in its
major and minor (receiver_beacons.py), so no two senders share one key. A
kiosk sends it as non-connectable advertising, and the kernel gives each such
advertising set a new non-resolvable random address. When two of those
addresses each re-advertised inside one poll window, the persistence test read
them as a pack and split Kiosk1's beacon into one unidentified object per
address: about 50 in one hour, which filled Traceback's New Objects list
(T0389).
"""
from __future__ import annotations

import pathlib

from custom_components.padspan_ha.beacon_identity import decide_split

_BUILDER = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha" / "snapshot_builder.py"

# Two non-resolvable random addresses that both persisted: what made the split.
_TWO_KEPT = ["13:A3:5A:5A:5A:04", "13:A2:5A:5A:5A:03"]


def test_a_receiver_beacon_is_named_after_the_receiver_that_sends_it() -> None:
    # The Master Bathroom kiosk (10:A0:5A:5A:5A:01) sends major 0x0100 + 0x5A = 346 and minor 0x5A01 = 23041. Its
    # beacon is named after it, never "iBeacon fde3b150" (T0389).
    from custom_components.padspan_ha.snapshot_builder import _receiver_beacon_names
    snap = {"ble": {"radios": [{"source": "10:A0:5A:5A:5A:01", "display_name": "Kiosk - Master Bathroom"},
                               {"source": "not-an-address", "display_name": "ESPHome proxy"}]}}
    names = _receiver_beacon_names(snap)
    assert names == {"ibeacon:fde3b150-2f64-43ba-aee9-867f75ee4a6f:346:23041":
                     {"source": "10:A0:5A:5A:5A:01", "name": "Kiosk - Master Bathroom"}}
    # The name and receiver_beacon_of on the object: test_the_snapshot_names_a_receiver_beacon_after_its_receiver runs
    # them through the real build (T0389).


def test_the_live_snapshot_sets_each_receiver_beacon_aside() -> None:
    # A receiver's own beacon is no device a user can move, rename or label: the copy that live_snapshot sends keeps
    # it on objects.receiver_beacons, off objects.list and off the summary's counts. An old per-address key goes too.
    from custom_components.padspan_ha.snapshot_builder import set_aside_receiver_beacons
    rb = {"key": "ibeacon:fde3b150-2f64-43ba-aee9-867f75ee4a6f:346:23041", "identified": True,
          "receiver_beacon_of": {"source": "10:A0:5A:5A:5A:01", "name": "Kiosk - Master Bathroom"}}
    old = {"key": "ibeacon:fde3b150-2f64-43ba-aee9-867f75ee4a6f:346:23055:10:A1:5A:5A:5A:02", "identified": False}
    tag = {"key": "ibeacon:426c7565-4368-6172-6d42-6561636f6e73:3838:4949", "identified": False}
    summary = {"total": 3, "unidentified": 2}
    snap = {"objects": {"list": [rb, tag, old], "summary": summary}}
    assert set_aside_receiver_beacons(snap) == 2
    assert snap["objects"]["list"] == [tag] and snap["objects"]["receiver_beacons"] == [rb, old]
    assert snap["objects"]["summary"] == {"total": 1, "unidentified": 1}
    assert summary == {"total": 3, "unidentified": 2}, "the cached summary is not changed in place"
    src = _BUILDER.read_text(encoding="utf-8")
    assert src.index("set_aside_receiver_beacons(snap)") < src.index('connection.send_result(msg["id"], {"snapshot": snap})')


def _ibeacon_keys(monkeypatch, uuid_hex: str, polls: int = 4) -> list[str]:
    """The ibeacon object keys of a real _build_live_snapshot (_ibeacon_objects)."""
    return sorted(_ibeacon_objects(monkeypatch, uuid_hex, polls))


def _ibeacon_objects(monkeypatch, uuid_hex: str, polls: int = 4) -> dict[str, dict]:
    """The ibeacon objects, by key, of a real _build_live_snapshot after `polls` builds of one beacon (major 346,
    minor 23041) heard from the two persisted addresses, in tests/test_merge_guard.py's stand-in house, with the
    Master Bathroom kiosk (10:A0:5A:5A:5A:01) as one of its receivers."""
    import asyncio
    from types import SimpleNamespace

    from custom_components.padspan_ha import snapshot_builder as SB
    from custom_components.padspan_ha.private_ble_resolver import PrivateBLEResolver
    from tests.test_merge_guard import _ad, _hass

    payload = bytes.fromhex("0215" + uuid_hex + "015a" + "5a01" + "c5")   # major 346, minor 23041, tx -59
    ads = [_ad(a, name="", manuf={76: payload}) for a in _TWO_KEPT]
    hass = _hass()
    bl = SimpleNamespace(get_snapshot=lambda max_ads=5000, max_age_s=14400: {
        "radios": [{"source": "s1", "name": "s1"},
                   {"source": "10:A0:5A:5A:5A:01", "name": "Kiosk - Master Bathroom"}],
        "advertisements": [dict(a) for a in ads], "diag": {"ok": True, "errors": []}})
    resolver = PrivateBLEResolver(hass)

    async def _res(_h):
        return resolver
    monkeypatch.setattr(SB, "get_bluetooth_live", lambda _h: bl)
    monkeypatch.setattr(SB, "_get_ble_resolver", _res)
    snap = None
    for _ in range(polls):
        snap = asyncio.run(SB._build_live_snapshot(hass))
    return {o["key"]: o for o in snap["objects"]["list"] if str(o.get("key", "")).startswith("ibeacon:")}


def test_the_snapshot_marks_each_receiver_beacon_as_a_single_sender(monkeypatch) -> None:
    """RUN through the real _build_live_snapshot (T0389): the receiver beacon heard from two persisted random
    addresses stays one object. An ordinary beacon heard the same way stays one object too until upstream's rule
    proves two beacons (beacon_identity.SharedBeacons: both addresses in use together for ten minutes), which these
    polls are too short for."""
    from custom_components.padspan_ha.receiver_beacons import RECEIVER_BEACON_UUID
    ours = _ibeacon_keys(monkeypatch, RECEIVER_BEACON_UUID.replace("-", ""))
    assert ours == [f"ibeacon:{RECEIVER_BEACON_UUID}:346:23041"], ours
    other = _ibeacon_keys(monkeypatch, "426c75654368617" + "26d42656163" + "6f6e73")   # 426c7565-4368-6172-6d42-6561636f6e73
    base = "ibeacon:426c7565-4368-6172-6d42-6561636f6e73:346:23041"
    assert other == [base], other


def test_the_snapshot_names_a_receiver_beacon_after_its_receiver(monkeypatch) -> None:
    """RUN through the real _build_live_snapshot (T0389): the Master Bathroom kiosk's beacon is named after it and
    carries receiver_beacon_of; an ordinary beacon with the same major and minor is neither."""
    from custom_components.padspan_ha.receiver_beacons import RECEIVER_BEACON_UUID
    ours = _ibeacon_objects(monkeypatch, RECEIVER_BEACON_UUID.replace("-", ""))[f"ibeacon:{RECEIVER_BEACON_UUID}:346:23041"]
    assert ours.get("name") == "Kiosk - Master Bathroom's own beacon", ours.get("name")
    assert ours.get("receiver_beacon_of") == {"source": "10:A0:5A:5A:5A:01", "name": "Kiosk - Master Bathroom"}, ours
    other = _ibeacon_objects(monkeypatch, "426c7565436861726d426561636f6e73")
    assert all("receiver_beacon_of" not in o and "own beacon" not in str(o.get("name")) for o in other.values()), other
