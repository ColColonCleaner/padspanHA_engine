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

from padspan_engine.beacon_identity import decide_split

# Two non-resolvable random addresses that both persisted: what made the split.
_TWO_KEPT = ["13:A3:5A:5A:5A:04", "13:A2:5A:5A:5A:03"]


def test_two_persisted_addresses_split_an_ordinary_beacon() -> None:
    d = decide_split(_TWO_KEPT, set(_TWO_KEPT), all_rpa=False, default_uuid=False, same_oui=False)
    assert d.split is True, d.reason


def test_a_single_sender_never_splits() -> None:
    d = decide_split(_TWO_KEPT, set(_TWO_KEPT), all_rpa=False, default_uuid=False, same_oui=False,
                     single_sender=True)
    assert d.split is False, d.reason
    assert "receiver beacon" in d.reason


def test_a_single_sender_never_splits_on_first_sighting() -> None:
    d = decide_split(_TWO_KEPT, None, all_rpa=False, default_uuid=False, same_oui=False, single_sender=True)
    assert d.split is False, d.reason
