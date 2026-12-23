"""Generous limits on what a command's message may hold (ws_common).

The hostile-input pass found these accepted and stored as sent: 100,000
characters and NUL characters in names, labels, notes and ids; 1e308 as a
position; lists of 10,000 entries; dicts nested 200 deep; walls keeping any
key they were sent. Each limit is far past a real home (its longest label is
81 characters, its ids 74, its furthest position 59 m, its longest setting
list 14 entries, its deepest record 5 levels) and refused at the schema, so
Home Assistant answers in words and the handler never runs.
"""

from __future__ import annotations

from padspan_engine import fabric_store


# A wall keeps a wall's own keys.

def _wall(**extra):
    return {"name": "Hall wall", "points_m": [[0, 0], [3, 0]], "floor_id": "main", "material": "drywall",
            "attenuation_dbm": 3, **extra}


def test_a_wall_keeps_its_own_keys_and_nothing_else():
    out = fabric_store.FabricStore._norm_barrier(_wall(id="bar_1", rail="none", invert_state=True,
                                                       linked_entity_id="binary_sensor.door",
                                                       linked_opener_entity_id=None, linked_lock_entity_id="lock.x",
                                                       zz_missing_field="x", script="<script>", map_id="m1"))
    assert set(out) == {"name", "points_m", "floor_id", "material", "attenuation_dbm", "id", "rail",
                        "invert_state", "linked_entity_id", "linked_opener_entity_id", "linked_lock_entity_id"}
    assert out["points_m"] == [[0.0, 0.0], [3.0, 0.0]] and out["invert_state"] is True


def test_a_wall_of_a_long_or_nul_name_or_too_many_points_is_refused():
    norm = fabric_store.FabricStore._norm_barrier
    assert norm(_wall(name="w" * 200)) is not None
    assert norm(_wall(name="w" * 201)) is None and norm(_wall(name="a\x00b")) is None
    assert norm(_wall(material="m" * 100_000)) is None
    assert norm(_wall(points_m=[[i, 0] for i in range(1000)])) is not None
    assert norm(_wall(points_m=[[i, 0] for i in range(1001)])) is None
