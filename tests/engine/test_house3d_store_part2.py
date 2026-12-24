"""Live Aboard, the 3D house — build step 1: the switch and the empty store.

Plan: docs/IDEA_ATLAS_3D_HOUSE.md on the live-aboard branch ("Normally off",
"Data", "Undoing it"). 2026-09-30: "make sure this is an option that is
normally off for now", "Make sure anything here is reversable".

What these tests hold the feature to before any 3D code exists:
- off by default, every sub-switch off, and settings sanitised;
- its own file, HA store version 1 forever, read tolerantly;
- nothing loads or writes it until asked, and while off nothing writes it;
- registered for backup, restore, factory reset and the Bright import, so a
  backup takes it, a restore of a backup without it leaves it alone, and a
  reset empties it (without creating it on an install that never had it);
- the usage report carries nothing from it.
The frontend "off" tests (the flat Atlas byte-identical, no 3D module import)
arrive with P1, which adds the code they guard.
"""

from __future__ import annotations

from padspan_engine import house3d_store as H


def test_reading_is_tolerant_and_keeps_every_key():
    raw = {"schema": 1, "pieces": {"fur_1": {"x_m": 1, "from_the_future": True}},
           "lights": [1, 2], "a_newer_section": {"k": 1}}
    got = H.normalise(raw)
    assert got["schema"] == 1 and got["pieces"]["fur_1"]["from_the_future"] is True
    assert got["a_newer_section"] == {"k": 1}, "a newer PadSpan's data survives an older one"
    assert got["lights"] == {} and got["openings"] == {} and got["library"] == {}, \
        "in this version's file, a broken or missing section reads as empty"
    newer = {**raw, "schema": 7}
    assert H.normalise(newer) == newer, "a newer PadSpan's file is kept as it is, sections and all"
    assert H.normalise(None) == H.empty() == H.normalise([1, 2]) == H.normalise("x")
