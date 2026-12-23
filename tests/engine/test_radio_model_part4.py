"""The radio model (radio_model.py), the one test (fabric_judge.py) and the one place that makes the model again
(fabric_refresh.py): the owner, 2026-12-11: "Make sure we are not patching everywhere, and that we have a cohesive
strategy around enhancing the location fabric", "You keep not using beacons that are portable properly", "in general
all beacons are portable, except the tv of course".

A made-up house of four rooms and six receivers; beacons of different strengths carried through it. One line per
receiver through all of them cannot say how far a reading is; the stays, each once and with its sender's own strength,
can. The same test judges every change, and the model is made again by itself when the points, a receiver or a wall
changed, and only then.
"""

from __future__ import annotations
from padspan_engine import fabric_refresh as fr


def test_only_a_real_change_of_the_guesses_resets_what_was_learnt_from_them():
    m = {"kind": "visits", "house": -60.0, "rx": {"a": [0.0, 2.0, 30, .8], "b": [1.0, 2.0, 2, .8]}}
    near = {**m, "rx": {"a": [1.5, 2.1, 31, .8], "b": [9.0, 3.0, 2, .8]}}        # b: two readings, says nothing
    assert fr.moved_on(m, near, False) is False and fr.moved_on(m, near, True) is True
    assert fr.moved_on(m, {**m, "rx": {"a": [3.5, 2.0, 30, .8]}}, False) is True
    assert fr.moved_on({"kind": "lines"}, m, False) is True
