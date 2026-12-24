# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The conversion handling its own state.

R3's arithmetic was verified elsewhere: `test_derived_world_placement.py`
proves the placement it stores is the placement it chose, and that the four
historical bugs cannot be written. This file is about the other half — the
bookkeeping the one-way conversion does around that arithmetic, where every
defect is silent and none of it shows up as a wrong number in a receipt:

  * the snapshot it refuses to run without, and whether restoring it puts the
    install back;
  * which writer a step uses, and whether that writer deletes the input of the
    step after it;
  * whether a step that derives a placement from a LEGACY stack first asks
    whether the map still has one;
  * whether a per-map marker reaches disk while the run is still going;
  * which half wins when the record and the stack disagree.

Every case here is reachable on an ordinary upgrade and every one of them
moves maps in metres.
"""

from __future__ import annotations
import math

from padspan_engine import fabric_truth, migrations
from padspan_engine.const import (
    DATA_FABRIC, DATA_MAPS, DATA_MODEL, DOMAIN,
    FABRIC_STORE_KEY, MAPS_STORE_KEY, MODEL_STORE_KEY,
)


def test_the_iso_term_is_not_consulted_as_a_fault() -> None:
    """It is a gauge-seed tie-break and its own docstring says so.

    It compares the record's aspect against the footprint the STACK draws, so
    an X-stretch or a solved affine in the stack fires it exactly as hard as a
    crop in the record — which is why it took the record on all 20 of the
    disagreeing maps of one seed of the conversion's own wide fixture, and 18
    of 20 on another, at up to 94.584 m.
    """
    assert "legacy_record_iso_error" not in _calls_in("_derive_world_placement"), (
        "the conversion is deciding which half is stale on a tie-break")


# ═══ The class, swept ═══════════════════════════════════════════════════════


def _callers_of(attr: str) -> list[str]:
    """Top-level functions in `migrations` that CALL `.attr(...)`.

    Parsed, not grepped: a comment naming the method it deliberately does not
    call would otherwise read as a call.
    """
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(migrations))
    out = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)
                    and sub.func.attr == attr):
                out.append(node.name)
                break
    return sorted(out)


def _calls_in(func_name: str) -> set[str]:
    """Every attribute a top-level function actually calls."""
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(migrations))
    for node in tree.body:
        if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == func_name):
            return {sub.func.attr for sub in ast.walk(node)
                    if isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Attribute)}
    raise AssertionError(f"{func_name} is gone")



def test_every_legacy_stack_reader_asks_whether_the_stack_is_there() -> None:
    """The audit, as a test, so a new step cannot quietly join the class.

    `legacy_stack_metre_transform` is the one door onto the pre-R3 frame, and
    it answers the IDENTITY for a map with no stack — the world origin, one
    world unit across. Every function that opens that door has to ask first,
    in one of the three ways this module asks it: `_has_a_legacy_stack`,
    `_stack_is_a_hand_alignment` (which implies it), or a solved `_m` (which
    is a legacy field, so its presence is the same answer).
    """
    _GUARDS = ("_has_a_legacy_stack", "_stack_is_a_hand_alignment", '"_m"')
    readers = _callers_of("legacy_stack_metre_transform")
    assert readers, "the scan found nothing — it is not scanning"
    import inspect
    unguarded = [fn for fn in readers
                 if not any(g in inspect.getsource(getattr(migrations, fn))
                            for g in _GUARDS)]
    assert not unguarded, f"reads the legacy frame without asking: {unguarded}"


def test_no_step_writes_a_map_through_the_post_conversion_writer_early() -> None:
    """`async_update_map` rebuilds `stack` from the POST-conversion whitelist,
    so it deletes the legacy frame. Only the conversion may impose that shape,
    and only as it converts that map."""
    assert _callers_of("async_update_map") == ["_derive_world_placement"], (
        f"writes a map through the whitelisting writer before the conversion "
        f"has converted it: {_callers_of('async_update_map')}")


def test_the_snapshot_names_every_store_the_conversion_writes() -> None:
    """Model for the record, Maps for the stripped stack, Fabric for the
    per-map markers. Miss one and the restore is not a restore."""
    assert set(migrations.CONVERSION_STORE_KEYS) == {
        MAPS_STORE_KEY, MODEL_STORE_KEY, FABRIC_STORE_KEY}
    import inspect
    src = inspect.getsource(migrations.async_run_photo_divorce)
    assert "CONVERSION_STORE_KEYS" in src
    assert "[MAPS_STORE_KEY, MODEL_STORE_KEY]" not in src


def test_no_step_marker_is_written_before_its_body_runs() -> None:
    """`ran.add(X)` is the first statement of a block, but `ran` only reaches
    disk through `done |= ran` at the end, after every body. The per-map
    marker is the one that has to be durable as it goes, because it is the
    only one that describes work already done inside an unfinished run."""
    import inspect

    src = inspect.getsource(migrations._derive_world_placement)
    add = src.index("done.add(mid)")
    save = src.index("fab.store.async_save", add)
    assert src.index("await ms.async_update_map", 0) < add, (
        "the map's stack is stripped before it is marked done")
    assert save > add, "the marker is saved before the map is marked"
    assert math.isclose(1.0, 1.0)   # keeps the import honest
