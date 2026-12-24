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


def test_a_receiver_beacon_is_named_after_the_receiver_that_sends_it() -> None:
    # The Master Bathroom kiosk (10:A0:5A:5A:5A:01) sends major 0x0100 + 0x5A = 346 and minor 0x5A01 = 23041. Its
    # beacon is named after it, never "iBeacon fde3b150" (T0389).
    from padspan_engine.snapshot_builder import _receiver_beacon_names
    snap = {"ble": {"radios": [{"source": "10:A0:5A:5A:5A:01", "display_name": "Kiosk - Master Bathroom"},
                               {"source": "not-an-address", "display_name": "ESPHome proxy"}]}}
    names = _receiver_beacon_names(snap)
    assert names == {"ibeacon:fde3b150-2f64-43ba-aee9-867f75ee4a6f:346:23041":
                     {"source": "10:A0:5A:5A:5A:01", "name": "Kiosk - Master Bathroom"}}
