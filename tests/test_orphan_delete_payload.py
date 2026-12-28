# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Deleting a ghost room polygon is not a placement write.

Both orphan-delete paths in `views/manage.js` rebuild the map's room_bounds
and push the WHOLE map back through `padspan_ha/maps_update`.  They used to
carry `stack: map.stack || {}` with it — the client's copy of the placement,
as this tab last saw it.

`MapsStore.async_update_map` replaced x_offset, y_offset, scale, rotation and
z_level whenever it was handed a dict, so the round trip was a full placement
write: a tab left open on the Manage page, one click on "Delete", and whatever
another tab had since realigned was back to what this one remembered.  Nothing
in the map data says a room polygon was deleted, so there was nothing to
undo it from.

A stack cannot HOLD a placement any more, so a stale copy of one cannot carry
it back — but the same defect survives on what the stack still does hold, and
the residue includes `tie_ins`, which is a list of saved constraints another
tab may have just added to.  The rule is unchanged and this is what checks it.

The payload now has no `stack` key at all, and `isinstance(stack, dict)` is
False for a key that is absent, so the store keeps what is on disk.

Re-adding the key passed the whole suite: nothing ran the payload the panel
builds.  This lifts both object literals out of the shipped file, evaluates
them in node, and posts the result through the real websocket handler onto a
real maps store — so what is measured is a stored placement, not a source file.

The two cases that post the payloads through the command maps_update are in
tests/engine/test_ws_maps_update.py, because the command is the engine's.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_VIEWS = _ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha" / "views"
_SCRIPT = Path(__file__).parent / "js" / "orphan_delete_payload.mjs"
_NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(_NODE is None, reason="node is not installed")


@pytest.fixture(scope="module")
def payloads() -> list[dict]:
    res = subprocess.run([_NODE, str(_SCRIPT), str(_VIEWS)],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)["payloads"]


def test_both_delete_paths_say_nothing_about_the_placement(payloads) -> None:
    """The single delete and the bulk delete, as the file ships them."""
    assert len(payloads) == 2
    for p in payloads:
        assert "stack" not in p, (
            "the orphan delete carries the client's copy of the placement again; "
            "a stale tab now overwrites another tab's realign on a polygon delete"
        )
        # The keys it DOES send are the ones a polygon delete is about.
        assert set(p) == {"map_id", "receivers", "room_bounds", "floor_id",
                          "calibration", "notes"}

