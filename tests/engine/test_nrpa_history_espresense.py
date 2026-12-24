"""Throwaway addresses heard only by ESPresense leave the history too (#91).

0.38.307 promised that an object on a non-resolvable private address (NRPA)
drops off the list after 15 minutes of silence and is not kept in the object
history. A tester with three ESPresense receivers found 12,021 of them, all
named `sd:0xfef1`, still in the history after 19 hours: the history grew from
4.9 MB to 12.2 MB, and Home Assistant stalled again.

The cause: ESPresense's MQTT message carries no address type, so the test for
an NRPA fell back to the 0x02 bit of the first byte. An NRPA is "random, top
two bits 00"; the other 46 bits are random, so the 0x02 bit is clear on half of
them (first byte 0x1C, say) and those were taken for public addresses: listed
and saved in the history for as long as ESPresense held them, 4 hours. And
ESPresense held every one of the others too: each build made all of them
objects again (24,000 next to a street) only to drop all but the last 15
minutes' (about 1,300), a second's work each build.

ESPresense does say it, in the id it gives a device (BleFingerprint.cpp, the
same since v3.0.0): a public address takes its own MAC as its id at priority 55
(ID_TYPE_PUBLIC_MAC), and an id of lower priority never replaces it. So an id
of the generic kinds only ever set below 55 (`sd:`, `md:`, `ad:`, `msft:`) was
given to an address that was not public. (`name:` is not one: a GATT query
sets it at 160.) Here, driven through ESPresense's own MQTT messages and the
real snapshot build.
"""

from __future__ import annotations

import pytest
from padspan_engine import snapshot_builder as SB

CROWD = "sd:0xfef1"
PUBLIC = "24:0A:C4:11:22:33"        # an Espressif board: public, first byte < 0x40, 0x02 clear
RESOLVABLE = "5C:11:22:33:44:55"    # top two bits 01: a phone's resolvable address


# ── The cause ────────────────────────────────────────────────────────────────

def test_an_nrpa_espresense_names_sd_is_one_whatever_its_0x02_bit() -> None:
    clear = {"kind": "ble", "address": "1C:4E:22:33:44:55", "espresense_id": CROWD, "name": CROWD}
    assert not int("1C", 16) & 0x02      # the half the old test missed
    assert SB._non_resolvable_private(clear)
    assert SB._non_resolvable_private({**clear, "address": "1E:4E:22:33:44:55"})


@pytest.mark.parametrize("esp_id", [CROWD, "sd:0000fe9f-25", "md:004c:23", "ad:0000feaa", "msft:cdp:0920"])
def test_every_espresense_id_below_a_public_mac_says_random(esp_id: str) -> None:
    assert SB._non_resolvable_private({"kind": "ble", "address": "1C:4E:22:33:44:55", "espresense_id": esp_id})


@pytest.mark.parametrize("obj", [
    # ESPresense's id for a public address is the address itself.
    {"address": PUBLIC, "espresense_id": "240ac4112233"},
    # Ids above a public MAC's priority can sit on a public address.
    {"address": PUBLIC, "espresense_id": "miTherm:240ac4112233"},
    {"address": PUBLIC, "espresense_id": "iBeacon:e2c56db5-dffb-48d2-b060-d0f5a71096e0-1-2"},
    {"address": PUBLIC, "espresense_id": "irk:9f2c"},
    # A GATT query names a public device "name:..." (priority 160).
    {"address": PUBLIC, "espresense_id": "name:living-room-tv"},
    # A radio that said public wins over any id.
    {"address": PUBLIC, "espresense_id": CROWD, "address_type": "public"},
    # No word from anyone (a Shelly, Tasmota, HA's mgmt channel): as before.
    {"address": PUBLIC},
    # A resolvable address is not a throwaway, whatever ESPresense calls it.
    {"address": RESOLVABLE, "espresense_id": CROWD},
    {"address": RESOLVABLE, "address_type": "random"},
    {"address": RESOLVABLE, "espresense_id": "irk:9f2c"},
    {"address": RESOLVABLE, "espresense_id": CROWD, "espresense_random": True},
], ids=["mac-id", "mitherm", "ibeacon", "irk", "queried-name", "radio-public", "untyped", "rpa-sd", "rpa-typed",
        "rpa-irk", "rpa-random-kind"])
def test_public_and_resolvable_addresses_are_never_taken_for_one(obj: dict) -> None:
    assert not SB._non_resolvable_private({"kind": "ble", **obj})


# ── Ids that say nothing alone, and ids that change ──────────────────────────

@pytest.mark.parametrize("esp_id", ["iBeacon:e2c56db5-dffb-48d2-b060-d0f5a71096e0-1-2", "exp:20", "apple:iphone13-2",
                                    "apple:findmy", "smarttag:28"])
def test_an_id_a_public_address_can_get_says_nothing_alone(esp_id: str) -> None:
    # A 0x02-clear throwaway with one of these is untold: as before, not one.
    assert not SB._non_resolvable_private({"kind": "ble", "address": "1C:4E:22:33:44:55", "espresense_id": esp_id})
    # Once any node gave it a random-kind id, it is.
    assert SB._non_resolvable_private({"kind": "ble", "address": "1C:4E:22:33:44:55", "espresense_id": esp_id,
                                       "espresense_random": True})
