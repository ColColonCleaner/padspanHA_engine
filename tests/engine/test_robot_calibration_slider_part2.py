"""The robot calibration slider and the fell-off alarm (the owner, 2026-12-11).

"Add a weight slider on card to have it, 1 major, 2 med, 3 minimal. This will determine how much the calibration is
tuned on each run. Have an emergency sensing routing to detect if the beacon has fallen off, and a flashing beacon fell
off on last run", then "don't change calibration points, add new ones where needed!", "heavy, med, light", "First
option for lite setting", and by form: a spot visited again by slider position (Heavy and Medium share the level's
weight, Light and Off add nothing there), room runs and cleaning pauses alike; the phone and the Atlas's robot button
told when the tag falls off; Apply to earlier runs kept.

vacuum_use.place_weight / decide_stop / LiveWatch (pure), and the Beacon program's points, Undo and alarm on the rig.
"""

from __future__ import annotations


def test_a_clean_told_anew_is_still_one_clean_for_the_findings():
    from padspan_engine import vacuum_findings as vf
    o = {"kind": "outing", "id": "bo_1", "ts": 5.0, "floor_id": "main", "frame": "ok", "track": [[0, 0.0, 0.0], [1, 1.0, 0.0]]}
    assert len(vf.tracks([o, {**o, "judged": 1}])) == 1
