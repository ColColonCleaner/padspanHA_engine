# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The conversion handling its own state.

R3's arithmetic was verified elsewhere: `test_derived_world_placement.py`
proves the placement it stores is the placement it chose, and that the four
historical bugs cannot be written. This file is about the other half — the
bookkeeping the one-way conversion does around that arithmetic, where every
defect is silent and none of it shows up as a wrong number in a receipt:

  * which writer a step uses, and whether that writer deletes the input of the
    step after it;
  * whether a step that derives a placement from a LEGACY stack first asks
    whether the map still has one.

`test_migration_conversion_state_part2.py` and `test_migrations_engine.py` run
the conversion for the snapshot's stores, the per-map marker and which half
wins when the record and the stack disagree.

Every case here is reachable on an ordinary upgrade and every one of them
moves maps in metres.
"""

from __future__ import annotations

from padspan_engine import migrations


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
