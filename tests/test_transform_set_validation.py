# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""`fabric_map_transform_set` takes a `transform` dict and stores it.

Two holes, both on the field that decides how big the house is.

**The scales were never sanitised.** The pose fields are — origin, rotation
and σ all come through `float(... or 0)` with a finite check — and the two
scales, which are the only fields whose VALUE can make a later conversion
raise, went straight to disk. `scale_x_m: null` is a `TypeError` in BOTH
`map_frac_to_metres` and `metres_to_map_frac`, i.e. every scanner, beacon,
barrier and calibration point on that map; `scale_x_m: 0` is worse, because it
does not raise — it is a singular matrix that answers the origin for every
point across the map and refuses every point back.

Reachable from the panel it ships with: Save Scale computes
`Math.round((imgW / ppm) * 10000) / 10000`, and `JSON.stringify(Infinity)` is
`null`, so a zero px/m posts a null scale rather than an error.

**The same write DROPPED `reference_measurements`.** The record is replaced by
the payload, so a caller that does not carry the provenance un-measures the
map — the identical "absent means delete" defect already fixed for σ, on the
field that decides whether a map can anchor the whole house to metres. Losing
it is not cosmetic: `measure_world_gauge` skips an unmeasured map, and with no
anchor anywhere the stack has no metre scale at all.

Both are now the writer's job, so no caller has to remember.

The handler is the engine's now (the engine package's ws_fabric.py). The ten cases that ran it for these rules are
in tests/engine/test_ws_fabric_placement.py. The case here reads the legacy file's decorators, which hold the access
rule that the bridge keeps.
"""

from __future__ import annotations


# ── who may call it, and the third field it deleted ──────────────────────────
#
# This handler writes where a map SITS. Every scanner, beacon, barrier and
# calibration point on it converts through the record, `measure_world_gauge`
# reads it to pin the whole house to metres, and `floor_id` decides which
# storey the rooms are drawn on. Its three siblings — align_to_stack,
# stack_rebuild and reanchor — have always required an admin; this one did
# not, so any authenticated HA user could move any map in the building.
#
# And `floor_id` was the third field on the "absent means delete" list, after
# σ and `reference_measurements`: `transform.setdefault("floor_id",
# DEFAULT_FLOOR_ID)` meant a payload that did not mention a floor moved the
# record to 'main'.

def test_the_command_is_admin_only_like_its_three_siblings() -> None:
    """Checked on the shipped decorator stack, because `require_admin` is a
    decorator and a unit call goes straight past it."""
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "custom_components" /
           "padspan_ha" / "ws_fabric.py").read_text(encoding="utf-8")
    # Two of the four siblings are deleted with the second copy of the
    # placement they repaired; these are the writers that remain.
    for name in ("ws_fabric_map_transform_set", "ws_fabric_map_reanchor"):
        i = src.index(f"async def {name}")
        assert "require_admin" in src[max(0, i - 500):i], (
            f"{name} rewrites a map's placement without an admin check"
        )
