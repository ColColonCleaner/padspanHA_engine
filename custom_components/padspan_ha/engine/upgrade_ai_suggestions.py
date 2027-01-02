# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the suggestions of an AI are upgraded, with each person's answer (docs/07_UPGRADE.md, 7.5.2).

Each type of session kept its suggestions in a form of its own. A suggestion that waits for an answer is upgraded only when
its floorplan is as the AI saw it. Otherwise the pre-engine version refused to save it too, and a note names it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from .upgrade_floorplans import stored_placement
from .upgrade_readers import as_dict, as_list, as_number, as_points, as_word, dict_of, seconds_ms
from .upgrade_run import Placement, Run

PLAN_AI = "padspan_ha.plan_ai"
# No present state has this hash, because the old store does not say what each suggestion was about.
UNKNOWN_BASIS = "0" * 64
# The old version's words for where a suggestion stands, and the person's answer in the new one. None: it waits.
ANSWERS = {
    "queued": None,
    "open": None,
    "undone": None,
    "later": "later",
    "not_now": "later",
    "duplicate": "right",
    "right": "right",
    "same": "right",
    "info": "right",
    "failure": "wrong",
    "wrong": "wrong",
    "committed_new": "new",
    "committed_correction": "change",
    "committed": "change",
}
# The same for a suggestion that is no longer one, as the note's type.
OMITTED = {
    "stale": "suggestion_out_of_date",
    "unmatched": "no_light_at_this_symbol",
    "refused": "floorplan_has_things_on_it",
}
WRONG_REASONS = {
    "wrong_place": "wrong_place",
    "nothing_there": "nothing_there",
    "already_here": "already_there",
    "wrong_kind": "wrong_type",
    "wrong_match": "wrong_match",
    "wrong_scale": "wrong_scale",
    "wrong_floor": "wrong_floor",
    "cant_tell": "cannot_tell",
}
DOOR_TYPES = ("hinged", "sliding", "pocket", "bifold")
DIRECTIONS = {"UP": "up", "DOWN": "down"}
LIGHT_SYMBOLS = ("pot", "pendant", "sconce")
# After its session is gone, a wrong suggestion has only a type and a place in the old store. The row of stairs needs a
# size too, so it gets the usual one.
MISSING_FACTS: dict[str, dict[str, Any]] = {
    "stairs": {"width_m": 1.0, "depth_m": 3.0, "rotation_degrees": 0.0, "stairs_shape": "straight"},
    "light": {"form_type": "unknown"},
    "railing": {},
}
Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Plan:
    """A floorplan that a session read. `is_same` says whether its image and its place are as the AI saw them."""

    key: str
    floorplan_id: int
    placement: Placement
    image_signatures: frozenset[str]
    place_signature: str
    is_same: bool = True

    def seen(self, facts: Mapping[str, Any], placement: Placement | None) -> Plan:
        """The floorplan for a session or for a suggestion that recorded these signatures."""
        is_same = (
            as_word(facts.get("image_sig")) in self.image_signatures and facts.get("place_sig") == self.place_signature
        )
        return replace(self, is_same=is_same, placement=placement or self.placement)


@dataclass(slots=True)
class Session:
    """One session that has its row, while its parts are created."""

    run: Run
    id: int
    key: str
    end_ms: int
    plans: Mapping[str, Plan]
    number: int = 0
    # Whether a question or a suggestion waits for a person.
    is_open: bool = False
    # The keys in `rejects` for the suggestions in this session.
    wrong_keys: set[str] = field(default_factory=set)

    def add_suggestions(self, session_type: str, stored: Mapping[str, Any]) -> None:
        if session_type == "stairs_and_lights":
            _add_finds(self, as_dict(stored, "suggestions"))
        elif session_type == "line_up":
            _add_items(self, as_dict(stored, "items"))
        elif session_type == "rooms":
            _add_rooms(self, as_dict(stored, "proposal"), as_dict(stored, "saved"))
        else:
            _add_lengths(self, as_dict(stored, "proposal"))

    def omit(self, note_type: str, key: str, plan: Plan | None = None) -> None:
        name = None
        if plan is not None:
            found = self.run.db.execute("SELECT name FROM floorplan WHERE id = ?", (plan.floorplan_id,)).fetchone()
            name = found[0]
        self.run.notes.add(PLAN_AI, "suggestion", note_type, f"{self.key}/{key}", name=name)

    def add(
        self,
        key: str,
        plan: Plan,
        suggestion_type: str,
        *,
        answer: str | None,
        place: Point | None = None,
        points: Sequence[Point] = (),
        reads: int = 1,
        needs_answer: bool = True,
        **values: Any,
    ) -> int | None:
        """One suggestion with its points. None: it waited for an answer, and its floorplan changed since the read."""
        waits = answer in (None, "later") and needs_answer
        if waits and not plan.is_same:
            self.omit("suggestion_out_of_date", key, plan)
            return None
        self.is_open |= waits
        self.number += 1
        if points:
            place = (sum(x for x, _ in points) / len(points), sum(y for _, y in points) / len(points))
        suggestion_id = self.run.add(
            "floorplan_suggestion",
            at_ms=self.end_ms,
            floorplan_id=plan.floorplan_id,
            source_type="ai",
            floorplan_ai_session_id=self.id,
            suggestion_number=self.number,
            suggestion_type=suggestion_type,
            found_in_read_count=max(1, reads),
            x_fraction=place[0] if place else None,
            y_fraction=place[1] if place else None,
            basis_sha256=UNKNOWN_BASIS,
            answer=answer,
            **values,
        )
        for position, (x, y) in enumerate(points):
            self.run.add(
                "floorplan_suggestion_point",
                at_ms=self.end_ms,
                floorplan_suggestion_id=suggestion_id,
                suggestion_type=suggestion_type,
                line_position=position,
                x_fraction=x,
                y_fraction=y,
            )
        return suggestion_id


def add_wrong_suggestion(run: Run, plans: Mapping[str, Plan], key: str, stored: Mapping[str, Any]) -> None:
    """A suggestion that a person called wrong in a session that the old version deleted. Its place is in meters. When the
    floorplan changed since then, the old version no longer used it."""
    plan = plans.get(str(stored.get("map_id")))
    x, y, kind = as_number(stored.get("x_m")), as_number(stored.get("y_m")), stored.get("kind")
    extra = MISSING_FACTS.get(str(kind))
    if plan is None or x is None or y is None or extra is None:
        run.notes.add(PLAN_AI, "suggestion", "suggestion_not_readable", key)
    elif not plan.seen(stored, None).is_same:
        run.notes.add(PLAN_AI, "suggestion", "suggestion_out_of_date", key)
    else:
        place = plan.placement.fractions(x, y)
        run.add(
            "floorplan_suggestion",
            at_ms=seconds_ms(stored.get("at")),
            floorplan_id=plan.floorplan_id,
            source_type="ai",
            suggestion_number=1,
            suggestion_type=kind,
            found_in_read_count=1,
            x_fraction=place[0],
            y_fraction=place[1],
            basis_sha256=UNKNOWN_BASIS,
            answer="wrong",
            wrong_reason=WRONG_REASONS.get(str(stored.get("why"))),
            **extra,
        )


def _answer(stored: Mapping[str, Any]) -> dict[str, Any]:
    """The person's answer, with the reason of a wrong suggestion."""
    answer, verdict = ANSWERS.get(str(stored.get("state"))), as_dict(stored, "verdict")
    reason = WRONG_REASONS.get(str(verdict.get("why"))) if answer == "wrong" else None
    return {"answer": answer, "wrong_reason": reason}


# -- the stairs and the lights --------------------------------------------------------------------------------------------


def _add_finds(session: Session, found: Mapping[str, Any]) -> None:
    """The stairs come before their railings in the old store, because a railing names its stairs."""
    stairs: dict[str, int] = {}
    for key, stored in found.items():
        suggestion, plan = dict_of(stored), session.plans.get(str(dict_of(stored).get("map_id")))
        state, kind = str(suggestion.get("state")), str(suggestion.get("kind"))
        if state == "failure":
            session.wrong_keys.add(str(as_dict(suggestion, "verdict").get("reject")))
        if state in OMITTED:
            session.omit(OMITTED[state], key, plan)
            continue
        geometry = as_dict(suggestion, "geom")
        values = _find_values(session, kind, suggestion, plan, geometry) if plan is not None else None
        # A railing beside stairs that a person called wrong has the state `settled`, and nobody has to answer it.
        if plan is None or values is None or (state not in ANSWERS and state != "settled"):
            session.omit("suggestion_not_readable", key, plan)
            continue
        if kind == "railing":
            values["stairs_suggestion_id"] = stairs.get(str(suggestion.get("of_stair")))
        reads, needs_answer = len(as_list(suggestion, "reads")), state != "settled"
        suggestion_id = session.add(
            key, plan, kind, reads=reads, needs_answer=needs_answer, **_answer(suggestion), **values
        )
        if kind == "stairs" and suggestion_id is not None:
            stairs[key] = suggestion_id


def _find_values(
    session: Session, kind: str, suggestion: Mapping[str, Any], plan: Plan, geometry: Mapping[str, Any]
) -> dict[str, Any] | None:
    """The place of a find on the image, and the facts that its type has. None: nothing can read it."""
    run, place = session.run, _middle_of_the_box(suggestion)
    x, y = as_number(geometry.get("x_m")), as_number(geometry.get("y_m"))
    if place is None and x is not None and y is not None:
        place = plan.placement.fractions(x, y)
    if place is None:
        return None
    target = str(suggestion.get("piece_id") or as_dict(suggestion, "match").get("target") or "")
    if kind == "light":
        object_id = run.db.execute(
            "SELECT o.id FROM house_object o JOIN entity e ON e.id = o.entity_id WHERE e.home_assistant_entity_id = ?",
            (target,),
        ).fetchone()
        symbol = geometry.get("symbol") if geometry.get("symbol") in LIGHT_SYMBOLS else "unknown"
        return {"place": place, "form_type": symbol, "house_object_id": object_id[0] if object_id else None}
    piece = run.pieces.get(target)
    found = {"place": place, "house_object_id": piece.object_id if piece is not None else None}
    if kind == "railing":
        side = geometry.get("side")
        return found | {"railing_sides": side if side in ("left", "right", "both") else None}
    size = _stairs_size(plan, geometry) if kind == "stairs" else None
    return None if size is None else found | size


def _middle_of_the_box(suggestion: Mapping[str, Any]) -> Point | None:
    """The place where the AI saw the thing: the middle of a box, in pixels on the image that the AI got."""
    box, frame = (
        [as_number(each) for each in as_list(suggestion, "box_px")],
        as_points({"f": [suggestion.get("frame")]}, "f"),
    )
    left, top, right, bottom = box if len(box) == 4 else (None, None, None, None)
    if left is None or top is None or right is None or bottom is None or not frame or min(frame[0]) <= 0:
        return None
    return (left + right) / 2 / frame[0][0], (top + bottom) / 2 / frame[0][1]


def _stairs_size(plan: Plan, geometry: Mapping[str, Any]) -> dict[str, Any] | None:
    width, depth = as_number(geometry.get("width_m")) or 0, as_number(geometry.get("depth_m")) or 0
    if width <= 0 or depth <= 0:
        return None
    return {
        "width_m": width,
        "depth_m": depth,
        "rotation_degrees": plan.placement.rotation_on_image(as_number(geometry.get("rotation")) or 0),
        "stairs_shape": geometry.get("shape") if geometry.get("shape") in ("l", "u") else "straight",
        "stairs_direction": DIRECTIONS.get(str(geometry.get("says"))),
    }


# -- the placements and the floors ----------------------------------------------------------------------------------------


def _add_items(session: Session, items: Mapping[str, Any]) -> None:
    for key, stored in items.items():
        item, plan = dict_of(stored), session.plans.get(str(dict_of(stored).get("map_id")))
        state, proposal = str(item.get("state")), as_dict(item, "proposal")
        if state in OMITTED:
            session.omit(OMITTED[state], key, plan)
            continue
        floor = session.run.house.floor_key(proposal.get("to_floor_id")) if item.get("kind") == "refile" else None
        placement = stored_placement(proposal, floor) if item.get("kind") != "refile" else None
        if plan is None or state not in ANSWERS or (floor is None and placement is None):
            session.omit("suggestion_not_readable", key, plan)
            continue
        answer = _answer(item)
        if state == "not_now" and not item.get("verdict"):
            # The old version itself selected this word for a small change, and nobody answered.
            answer["answer"] = None
        if placement is None:
            reason, floor_id = _floor_reason(as_dict(proposal, "why")), session.run.house.floors[floor or ""]
            session.add(key, plan, "floor", floor_id=floor_id, source_reason=reason, **answer)
            continue
        suggestion_id = session.add(key, plan, "placement", **answer)
        if suggestion_id is not None:
            session.run.add(
                "floorplan_suggestion_placement",
                at_ms=session.end_ms,
                floorplan_suggestion_id=suggestion_id,
                placed_origin_x_m=placement.origin_x_m,
                placed_origin_y_m=placement.origin_y_m,
                placed_width_m=placement.width_m,
                placed_depth_m=placement.depth_m,
                placed_rotation_degrees=placement.rotation_degrees,
                placed_shear_degrees=placement.shear_degrees,
            )


def _floor_reason(why: Mapping[str, Any]) -> str | None:
    """The floorplan's title and its room names, as the AI read them."""
    return ", ".join(str(text) for text in (why.get("title"), *as_list(why, "rooms")) if text) or None


# -- a printed length -----------------------------------------------------------------------------------------------------


def _add_lengths(session: Session, proposal: Mapping[str, Any]) -> None:
    """The printed length in each direction. One that a person saved is a known length now."""
    for axis, stored in as_dict(proposal, "axes").items():
        ends, meters = as_points(dict_of(stored), "ends_frac"), as_number(dict_of(stored).get("metres"))
        if len(ends) != 2 or meters is None or meters <= 0:
            # The old version has an entry for each direction, also where the AI found no length.
            continue
        plan = next(iter(session.plans.values()))
        saved = session.run.db.execute(
            "SELECT 1 FROM floorplan_known_length WHERE floorplan_id = ? AND first_point_x_fraction = ?"
            " AND first_point_y_fraction = ? AND second_point_x_fraction = ? AND second_point_y_fraction = ?",
            (plan.floorplan_id, *ends[0], *ends[1]),
        ).fetchone()
        session.add(axis, plan, "known_length", answer="new" if saved else None, points=ends, length_m=meters)


# -- the rooms, the doors and the windows ---------------------------------------------------------------------------------


def _add_rooms(session: Session, proposal: Mapping[str, Any], saved: Mapping[str, Any]) -> None:
    """Everything here has its place in meters, by the placement that the floorplan had for this session."""
    items = _saved_items(session.run, saved)
    for name, stored in as_dict(proposal, "rooms").items():
        room, key = dict_of(stored), f"room:{name}"
        corners = as_points(room, "outline_m")
        plan = _plan_at(session, corners, as_list(room, "plans"))
        if len(corners) < 3 or plan is None:
            session.omit("suggestion_not_readable", key, plan)
            continue
        reads = sum(1 for read in as_list(room, "reads_m") if read)
        _add_outline(session, key, plan, corners, name, reads, name, "change" if key in saved else None)
    for key, stored in as_dict(proposal, "spaces").items():
        space = dict_of(stored)
        # A person put this space into a room or into another space, which has its outline now.
        if space.get("merged_into"):
            continue
        corners = as_points(space, "outline_m")
        plan = _plan_at(session, corners)
        if len(corners) < 3 or plan is None:
            session.omit("suggestion_not_readable", key, plan)
            continue
        printed, reads = str(space.get("name") or "").strip(), len(as_list(space, "reads"))
        room_name = str(space.get("new") or "") if key in saved else ""
        _add_outline(session, key, plan, corners, printed, reads, room_name, "new" if key in saved else None)
    for key, stored in as_dict(proposal, "openings").items():
        _add_opening(session, key, dict_of(stored), key in saved, items.get(key, {}))
    for key, stored in as_dict(proposal, "stairs").items():
        _add_stairs_of_rooms(session, key, dict_of(stored), key in saved, items.get(key, {}))


def _saved_items(run: Run, saved: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """What the old version wrote for each saved item: the thing's key, and its record before that."""
    batches = as_dict(run.stores.data("plan_ai"), "room_batches")
    return {
        str(item.get("item_id")): item
        for key in {str(key) for key in saved.values()}
        for item in map(dict_of, as_list(dict_of(batches.get(key)), "items"))
    }


def _plan_at(session: Session, places: Sequence[Point], keys: Sequence[Any] = ()) -> Plan | None:
    """The floorplan whose image shows the middle of these places. The old store says it only for a room."""
    if not places:
        return None
    x, y = sum(x for x, _ in places) / len(places), sum(y for _, y in places) / len(places)
    plans = [plan for plan in session.plans.values() if not keys or plan.key in keys]

    def shows(plan: Plan) -> bool:
        return all(0 <= fraction <= 1 for fraction in plan.placement.fractions(x, y))

    return next((plan for plan in plans if shows(plan)), plans[0] if plans else None)


def _add_outline(
    session: Session,
    key: str,
    plan: Plan,
    corners: Sequence[Point],
    name: str,
    reads: int,
    room_name: str,
    answer: str | None,
) -> None:
    session.add(
        key,
        plan,
        "room",
        answer=answer,
        points=[plan.placement.fractions(x, y) for x, y in corners],
        reads=reads,
        source_name=name or None,
        room_id=session.run.house.rooms.get(room_name),
    )


def _add_opening(
    session: Session, key: str, opening: Mapping[str, Any], is_saved: bool, item: Mapping[str, Any]
) -> None:
    ends = as_points({"ends": [opening.get("a_m"), opening.get("b_m")]}, "ends")
    plan = _plan_at(session, ends)
    if plan is None:
        # The old version found no wall for it, so a person could not save it either.
        session.omit("opening_at_no_wall", key)
        return
    existing = as_dict(opening, "existing")
    target = str(item.get("target") or "").partition("/")[2] or str(existing.get("id") or "")
    answer = ("change" if item.get("before") or not item else "new") if is_saved else None
    if answer is None and opening.get("relation") == "already_there":
        answer = "right"
    is_window, door_type = opening.get("kind") == "window", opening.get("type")
    session.add(
        key,
        plan,
        "window" if is_window else "door",
        answer=answer,
        points=[plan.placement.fractions(x, y) for x, y in ends],
        reads=int(as_number(opening.get("reads")) or 1),
        door_type=door_type if door_type in DOOR_TYPES and not is_window else None,
        floor_component_id=session.run.openings.get(target),
    )


def _add_stairs_of_rooms(
    session: Session, key: str, stairs: Mapping[str, Any], is_saved: bool, item: Mapping[str, Any]
) -> None:
    geometry = as_dict(stairs, "geom")
    places = as_points({"at": [[geometry.get("x_m"), geometry.get("y_m")]]}, "at")
    plan = _plan_at(session, places)
    size = _stairs_size(plan, geometry) if plan is not None else None
    if plan is None or size is None:
        session.omit("suggestion_not_readable", key, plan)
        return
    relation = stairs.get("relation")
    target = str(item.get("target") or "").partition("/")[2]
    # Stairs that stand over other ones are new, and the old store names the other ones.
    target = target or (str(stairs.get("target")) if relation in ("correction", "duplicate") else "")
    piece = session.run.pieces.get(target)
    answer = ("change" if relation == "correction" else "new") if is_saved else None
    session.add(
        key,
        plan,
        "stairs",
        answer="right" if answer is None and relation == "duplicate" else answer,
        place=plan.placement.fractions(*places[0]),
        reads=int(as_number(stairs.get("reads")) or 1),
        house_object_id=piece.object_id if piece is not None else None,
        **size,
    )
