# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the sessions in which an AI read floorplans are upgraded (docs/07_UPGRADE.md, 7.5.2).

The pre-engine version kept them in the store `plan_ai`, in one part for each type of session. A session has its floorplans
with the AI's answers, its questions, and what it proposed. `upgrade_ai_suggestions.py` creates the suggestions. The
store also has each suggestion that a person called wrong, for the sessions that came later.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from typing import Any

from . import upgrade_ai_suggestions
from .upgrade_ai_suggestions import PLAN_AI, Plan, Session
from .upgrade_floorplans import plans_of, stored_placement
from .upgrade_readers import as_dict, as_list, as_number, as_points, as_size, dict_of, seconds_ms
from .upgrade_run import Run

# The store's parts with sessions, and their type.
SESSION_TYPES = {"scales": "scale", "lineups": "line_up", "rooms": "rooms", "sessions": "stairs_and_lights"}
QUESTION_TYPES = {"confirm_dimension": "printed_length", "tap_corners": "same_corners"}
MOST_QUESTIONS = 3
WORD = re.compile(r"[a-z][a-z0-9_]*")


def create(run: Run) -> None:
    """Creates the sessions in the order of their starts, and then each other suggestion that a person called wrong."""
    store = run.stores.data("plan_ai")
    plans = _present_plans(run)
    found = [(part, key, dict_of(stored)) for part in SESSION_TYPES for key, stored in as_dict(store, part).items()]
    used: set[str] = set()
    for part, key, stored in sorted(found, key=lambda each: as_number(each[2].get("started_at")) or 0):
        used |= _add_session(run, plans, part, key, stored)
    for key, stored in as_dict(store, "rejects").items():
        if key not in used:
            upgrade_ai_suggestions.add_wrong_suggestion(run, plans, key, dict_of(stored))


def _present_plans(run: Run) -> dict[str, Plan]:
    """Each floorplan with the signatures that the old version computed for its image and its placement."""
    records = as_dict(run.stores.data("model"), "map_transforms")
    found = {}
    for plan in plans_of(run):
        key, image, record = str(plan["id"]), as_dict(plan, "image"), records.get(str(plan["id"]))
        texts = (image.get("sha256") or plan.get("updated"), plan.get("updated") or image.get("sha256"))
        place = json.dumps(record, sort_keys=True).encode()
        found[key] = Plan(
            key,
            run.house.floorplans[key],
            run.house.placements[key],
            image_signatures=frozenset(re.sub(r"[^a-zA-Z0-9]", "", str(text or ""))[:32] for text in texts),
            place_signature=hashlib.sha256(place).hexdigest()[:16] if isinstance(record, dict) else "",
        )
    return found


def _add_session(run: Run, present: Mapping[str, Plan], part: str, key: str, stored: Mapping[str, Any]) -> set[str]:
    """One session with its reads, its questions and its suggestions. Gives the key of each wrong suggestion that it has."""
    start_ms = seconds_ms(stored.get("started_at")) or run.now_ms
    plans: dict[str, tuple[Plan, dict[str, Any]]] = {}
    for facts in map(dict_of, as_list(stored, "plans")):
        plan_key = str(facts.get("map_id"))
        if plan_key not in present:
            run.notes.add(PLAN_AI, "ai_session", "floorplan_of_ai_not_found", key, old_value=plan_key)
            continue
        plan = present[plan_key]
        # The places of a session about the rooms come from the placement that it has in its own record.
        placement = stored_placement(as_dict(facts, "t"), plan.placement.floor)
        plans[plan_key] = (plan.seen(facts, placement), facts)
    if not plans:
        return set()
    session_type = SESSION_TYPES[part]
    session_id = run.add("floorplan_ai_session", at_ms=start_ms, session_type=session_type, start_ms=start_ms)
    run.ai_sessions[part, key] = session_id
    end_ms = max(start_ms, seconds_ms(stored.get("finished_at")) or start_ms)
    session = Session(run, session_id, key, end_ms, {plan_key: plan for plan_key, (plan, _) in plans.items()})
    _add_reads(session, session_type, stored, list(plans.values()), start_ms)
    if session_type == "line_up":
        _add_questions(session, stored, {plan_key: facts for plan_key, (_, facts) in plans.items()})
    session.add_suggestions(session_type, stored)
    _end(session, stored)
    return session.wrong_keys


def _end(session: Session, stored: Mapping[str, Any]) -> None:
    """Ends the session, unless it waits for a person. The old version called a session done when the AI was done."""
    left = as_number(as_dict(stored, "abandoned").get("at"))
    end_ms = max(session.end_ms, seconds_ms(left) or 0)
    if left is not None or (stored.get("status") == "cancelled" and not session.is_open):
        reason = "user"
    elif session.is_open:
        return
    else:
        reason = "finished" if session.number or stored.get("status") in ("done", "needs_help") else "failed"
    session.run.db.execute(
        "UPDATE floorplan_ai_session SET end_ms = ?, end_reason = ? WHERE id = ?", (end_ms, reason, session.id)
    )


# -- the reads ------------------------------------------------------------------------------------------------------------


def _add_reads(
    session: Session,
    session_type: str,
    stored: Mapping[str, Any],
    plans: list[tuple[Plan, dict[str, Any]]],
    start_ms: int,
) -> None:
    """The AI's answers, as the old version kept them. A floorplan with no answer gets a read that failed."""
    reads: list[tuple[Plan, Any, bool]] = []
    for plan, facts in plans:
        answers = _answers(session_type, stored, plan.key, facts)
        # The old version took the answers from an earlier session where it had them, and paid nothing.
        reads += [(plan, answer, facts.get("reused") is not True) for answer in answers or [None]]
    paid = sum(1 for _, answer, is_paid in reads if answer is not None and is_paid)
    cost = as_number(stored.get("est_usd"))
    error, status = str(stored.get("error") or ""), str(stored.get("status") or "")
    failure = error if WORD.fullmatch(error) else status if status in ("cancelled", "out_of_time") else "no_answer"
    for number, (plan, answer, is_paid) in enumerate(reads, 1):
        has_cost = cost is not None and cost >= 0 and is_paid and answer is not None
        session.run.add(
            "floorplan_ai_read",
            at_ms=start_ms,
            floorplan_ai_session_id=session.id,
            read_number=number,
            floorplan_id=plan.floorplan_id,
            start_ms=start_ms,
            end_ms=session.end_ms,
            ai_answer=None if answer is None else json.dumps(answer, ensure_ascii=False),
            estimated_cost_usd=(cost or 0) / paid if has_cost else None,
            failure_code=failure if answer is None else None,
        )


def _answers(session_type: str, stored: Mapping[str, Any], key: str, facts: Mapping[str, Any]) -> list[Any]:
    if session_type == "rooms":
        return as_list(facts, "reads")
    if session_type == "stairs_and_lights":
        # The old version kept only what it found in the answer.
        found = [each for each in map(dict_of, as_dict(stored, "suggestions").values()) if each.get("map_id") == key]
        names = ("kind", "box_px", "frame", "geom")
        return [[{name: each.get(name) for name in names} for each in found]] if facts.get("answered") or found else []
    # The AI read each printed length again from a closer picture.
    lengths = [length for length in map(dict_of, as_list(facts, "dims")) if length.get("read") is True]
    return [facts["read_a"], *lengths] if facts.get("read_a") else []


# -- the questions --------------------------------------------------------------------------------------------------------


def _add_questions(session: Session, stored: Mapping[str, Any], facts: Mapping[str, Mapping[str, Any]]) -> None:
    number = 0
    for question in map(dict_of, as_list(stored, "questions")):
        plan = session.plans.get(str(question.get("map_id")))
        values = _question(session, question) if plan is not None else None
        if plan is None or values is None or number == MOST_QUESTIONS:
            session.run.notes.add(
                PLAN_AI, "ai_question", "question_not_readable", session.key, old_value=question.get("id")
            )
            continue
        number += 1
        asked_ms = seconds_ms(question.get("asked_at")) or session.end_ms
        session.is_open |= values["answer"] is None
        session.run.add(
            "floorplan_ai_question",
            at_ms=asked_ms,
            floorplan_ai_session_id=session.id,
            question_number=number,
            floorplan_id=plan.floorplan_id,
            **values,
        )
        for position, (x, y) in enumerate(_question_points(question, facts[plan.key]), 1):
            session.run.add(
                "floorplan_ai_question_point",
                at_ms=asked_ms,
                floorplan_ai_session_id=session.id,
                question_number=number,
                point_number=position,
                x_fraction=x,
                y_fraction=y,
            )


def _question(session: Session, question: Mapping[str, Any]) -> dict[str, Any] | None:
    """The facts and the answer of one question. None: nothing can read it."""
    question_type = QUESTION_TYPES.get(str(question.get("kind")))
    state, answer = question.get("state"), question.get("answer")
    if question_type == "same_corners":
        other = session.run.house.floorplans.get(str(question.get("other_map_id")))
        if other is None:
            return None
        has_corners = len(as_points(dict_of(answer), "taps")) == 4
        word = "skipped" if state == "skipped" else "corners" if has_corners else None
        fits_not = int(state == "failed" and word == "corners")
        return {
            "question_type": question_type,
            "other_floorplan_id": other,
            "answer": word,
            "corners_did_not_fit": fits_not,
        }
    read = as_dict(question, "ai")
    length = as_number(read.get("metres"))
    if question_type is None or length is None or length <= 0:
        return None
    typed = as_size(dict_of(answer).get("metres"))
    return {
        "question_type": question_type,
        "printed_text": str(read.get("text") or f"{length:g} m"),
        "read_length_m": length,
        "answer": (
            "skipped" if state == "skipped" else "other_length" if typed else "right" if answer == "yes" else None
        ),
        "typed_length_m": None if typed is None else min(max(typed, 0.1), 200),
    }


def _question_points(question: Mapping[str, Any], facts: Mapping[str, Any]) -> list[tuple[float, float]]:
    """The ends of a printed length, or the corners. A tap on the question's floorplan comes before the one on the other."""
    size = as_points({"size": [facts.get("size_px")]}, "size")
    if question.get("kind") == "tap_corners":
        return as_points(as_dict(question, "answer"), "taps")
    ends = as_points(question, "ticks_px")[:2]
    return [(x / size[0][0], y / size[0][1]) for x, y in ends] if size and min(size[0]) > 0 else []
