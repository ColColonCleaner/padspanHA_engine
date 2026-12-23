# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The world gauge is STORED, written once, and nothing else may set it.

`find_metre_anchor` divided a measured map's `scale_x_m` by its world
footprint, and `legacy_world_footprint` reads the stack. R3 derives the stack from
the metric record, so measuring the record's units off that stack would be
this project's own bug class relocated — a quantity defined in terms of the
thing defined in terms of it. The gauge had to stop being measured before R3
could be built, or R3 would be built on a loop.

What that costs is one stored field and one rule: WRITE ONCE. A gauge that
re-measured on every write would be the per-render measurement again with a
delay on it, and the failure would be worse for being sticky — the house's
metre scale moving whenever a map was added, re-measured or re-ordered,
silently rescaling every room and every scanner that had not moved.
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine import fabric_truth
from padspan_engine.model_store import ModelStore


def _map(mid: str, *, master: bool, scale: float = 1.0, ar: float = 0.75) -> dict:
    return {"id": mid, "floor_id": "main", "name": mid.title(),
            "image": {"width": 1600, "height": int(1600 * ar)},
            "stack": {"is_master": master, "scale": scale, "scale_x_adj": 1.0,
                      "ref_ar": ar, "rotation": 0,
                      "x_offset": 0.0 if master else 0.2,
                      "y_offset": 0.0 if master else -0.1}}


def _measured(sx: float, sy: float) -> dict:
    return {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": sx,
            "scale_y_m": sy, "rotation_rad": 0.0, "shear_rad": 0.0,
            "floor_id": "main", "reference_measurements": [{"m": 1}]}


def _mdl(transforms: dict) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.engine = MagicMock()
    s.store = AsyncMock()
    s.store.async_save = AsyncMock()
    s.fabric = None
    s.data = {"map_transforms": transforms}
    return s


# ── it is stored, and it is one scalar ───────────────────────────────────────

@pytest.mark.asyncio
async def test_the_seed_is_written_to_the_model_store() -> None:
    maps = [_map("ground", master=True)]
    mdl = _mdl({"ground": _measured(20.0, 15.0)})

    g = await mdl.async_ensure_world_gauge(maps)

    assert g == {"m_per_unit": 20.0, "source_map_id": "ground"}
    assert mdl.data["world_gauge"] == {"m_per_unit": 20.0, "source_map_id": "ground"}
    mdl.store.async_save.assert_awaited()
    # The snapshot the panel reads carries it.
    assert mdl.snapshot()["world_gauge"] == {"m_per_unit": 20.0,
                                             "source_map_id": "ground"}


@pytest.mark.asyncio
async def test_it_is_written_once_and_a_re_measure_does_not_rescale_the_house() -> None:
    """The rule the whole design rests on.

    Re-measuring a plan means "this plan is a different size than I thought".
    It does not mean "the house is a different size than I thought". Under the
    old per-render measurement it meant both, because the anchor map's record
    WAS the house scale — so correcting one plan silently moved every room,
    scanner and barrier in the building, including on floors the owner had
    never touched.
    """
    maps = [_map("ground", master=True)]
    mdl = _mdl({"ground": _measured(20.0, 15.0)})
    await mdl.async_ensure_world_gauge(maps)

    # The owner re-measures the same plan: it is really 25 m across.
    mdl.data["map_transforms"]["ground"] = _measured(25.0, 18.75)
    again = await mdl.async_ensure_world_gauge(maps)

    assert again == {"m_per_unit": 20.0, "source_map_id": "ground"}
    assert mdl.data["world_gauge"]["m_per_unit"] == 20.0
    # The MAP's placement follows the re-measure, which is what it meant.
    assert mdl.map_transform("ground")["scale_x_m"] == 25.0


@pytest.mark.asyncio
async def test_nothing_measured_is_a_refusal_not_a_fabricated_scale() -> None:
    maps = [_map("ground", master=True)]
    unmeasured = {k: v for k, v in _measured(20.0, 15.0).items()
                  if k != "reference_measurements"}
    mdl = _mdl({"ground": unmeasured})

    assert await mdl.async_ensure_world_gauge(maps) is None
    assert fabric_truth.metre_gauge(mdl) is None
    assert mdl.data.get("world_gauge") in (None, {"m_per_unit": None,
                                                  "source_map_id": None})
    mdl.store.async_save.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_choice_is_logged_with_the_map_and_the_reason(caplog) -> None:
    """A one-time judgement is being frozen; the owner has to be able to see
    that it happened and which picture it was taken from."""
    maps = [_map("ground", master=True)]
    mdl = _mdl({"ground": _measured(20.0, 15.0)})

    with caplog.at_level(logging.INFO,
                         logger="padspan_engine.model_store"):
        await mdl.async_ensure_world_gauge(maps)

    msg = "\n".join(r.getMessage() for r in caplog.records)
    assert "World gauge set" in msg, msg
    assert "ground" in msg and "20.0" in msg, msg
    assert "master" in msg, "the log does not say WHY this map was chosen"


# ── which map, and never the array's opinion ────────────────────────────────

@pytest.mark.asyncio
async def test_the_master_map_defines_the_world_unit() -> None:
    """World units ARE the master's picture: its stack is the identity."""
    ground = _map("zzz_ground", master=True)
    annex = _map("aaa_annex", master=False)
    mdl = _mdl({"zzz_ground": _measured(20.0, 15.0),
                "aaa_annex": _measured(24.0, 18.0)})

    g = await mdl.async_ensure_world_gauge([annex, ground])

    assert g["source_map_id"] == "zzz_ground", (
        "the gauge came from a map that sorts first rather than the master")
    assert g["m_per_unit"] == 20.0


def test_the_seed_is_the_same_in_any_order() -> None:
    """The 20% swing, measured, and then removed.

    Both maps are internally self-consistent, so the old candidate loop
    accepted whichever came first — and the two are measured at different
    scales, which is an ordinary two-plan install.
    """
    ground = _map("ground", master=True)
    annex = _map("annex", master=False)
    mdl = _mdl({"ground": _measured(20.0, 15.0),
                "annex": _measured(24.0, 18.0)})

    forward = fabric_truth.measure_world_gauge([ground, annex], mdl)
    reverse = fabric_truth.measure_world_gauge([annex, ground], mdl)

    assert forward == reverse
    assert forward["m_per_unit"] == 20.0
    # What the other order used to give, and what it cost.
    alone = fabric_truth.measure_world_gauge([annex], mdl)
    assert alone["m_per_unit"] == 24.0
    swing = abs(alone["m_per_unit"] - forward["m_per_unit"]) / forward["m_per_unit"]
    assert swing == pytest.approx(0.20), "the fixture no longer shows the swing"
    a = fabric_truth.legacy_stack_metre_transform(ground, forward)
    b = fabric_truth.legacy_stack_metre_transform(ground, alone)
    assert fabric_truth.placement_disagreement_m(a, b) == pytest.approx(5.0, abs=1e-6)


# ── survivors worth closing ─────────────────────────────────────────────────

def test_a_trimmed_master_loses_to_a_clean_map() -> None:
    """The master is preferred BECAUSE its picture defines the unit — which
    is only a reason while its record still describes that picture.

    An install whose master was trimmed by a pre-0.36 build and whose second
    plan is clean is an ordinary two-plan house with one damaged photo, and
    taking the master's scale there hands every floor the trim's error. The
    master's preference is inside the self-consistency test, not beside it.
    """
    trimmed_master = _map("ground", master=True, ar=0.25)
    clean = _map("annex", master=False)
    mdl = _mdl({
        # 20 m across a world width of 1.0, 10 m down a world height of 0.25.
        "ground": _measured(20.0, 10.0),
        "annex": _measured(20.0, 15.0),
    })

    assert fabric_truth.legacy_record_iso_error(
        trimmed_master, mdl.map_transform("ground")) == pytest.approx(1.0)

    g = fabric_truth.measure_world_gauge([trimmed_master, clean], mdl)

    assert g["source_map_id"] == "annex", (
        "a trimmed master set the house scale; every floor inherits its error")
    assert g["m_per_unit"] == 20.0
    assert "matches its own picture" in g["source_reason"], g["source_reason"]


def test_the_seed_is_deterministic_with_no_master_to_prefer() -> None:
    """Determinism is the property, not the direction of the tie-break.

    With no master the two measured maps rank equally, and WHICH of them wins
    is arbitrary — but it must not be "whichever the array happened to put
    first", because that is the 20% swing R2 exists to remove. A map being
    added, deleted or re-sorted must not re-scale the house.
    """
    a = _map("aaa", master=False)
    b = _map("bbb", master=False)
    mdl = _mdl({"aaa": _measured(20.0, 15.0), "bbb": _measured(24.0, 18.0)})

    assert (fabric_truth.measure_world_gauge([a, b], mdl)
            == fabric_truth.measure_world_gauge([b, a], mdl))
    # ...and deleting the map that did NOT win leaves the gauge alone.
    winner = fabric_truth.measure_world_gauge([a, b], mdl)["source_map_id"]
    loser = "bbb" if winner == "aaa" else "aaa"
    kept = [m for m in (a, b) if m["id"] != loser]
    assert fabric_truth.measure_world_gauge(kept, mdl)["source_map_id"] == winner
