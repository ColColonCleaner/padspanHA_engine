# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How a person's answers to the findings are upgraded (docs/07_UPGRADE.md, 7.8.1).

The old list named a finding only by a hash over its type and its things. The things are the home's scanners and
rooms, so the upgrade computes the hash of each possible finding and looks each old answer up there.
"""

from __future__ import annotations

import hashlib
from itertools import permutations
from typing import Any

from .upgrade_readers import as_dict, as_number, as_word, dict_of, seconds_ms
from .upgrade_run import Run

FIRST = "padspan_ha.vacuum"
SCANNER_FINDINGS = {
    "weak": "scanner_weak",
    "weak_side": "scanner_weak_side",
    "silent": "scanner_silent",
    "few_packets": "scanner_few_packets",
    "moved": "scanner_misplaced",
    "other_floor": "scanner_misplaced",
}
# The Cleanup card's words.
DOUBTS = {"misplaced": "scanner_misplaced", "changed": "scanner_changed"}
ANSWERS = {
    "door_open": "door_open",
    "door_closed": "door_closed",
    "open_space": "open_edge",
    "merge": "merge",
    "wall": "built_wall",
}
# For this long, the answer `later` hid a finding.
LATER_MS = 7 * 86_400_000
# A finding: its type, and its things by their columns.
Finding = tuple[str, tuple[tuple[str, int], ...]]


def create(run: Run) -> None:
    found: dict[Finding, tuple[int, str, int | None]] = {}
    possible = _possible_findings(run)
    lost = 0
    for at_ms, key, answer in sorted(_old_answers(run)):
        finding = possible.get(key)
        if finding is None or not answer or (answer in ANSWERS.values() and finding[0] != "open_edge"):
            lost += 1
        else:
            found[finding] = (at_ms, answer, None)
    cleanup = as_dict(run.stores.data("vacuum"), "cleanup")
    for source, stored in as_dict(cleanup, "radios_ok").items():
        doubt = as_word(stored)
        if source in run.scanners and doubt in DOUBTS:
            found[(DOUBTS[doubt], (("scanner_id", run.scanners[source]),))] = (run.now_ms, "right", None)
        else:
            lost += 1
    for key, count in as_dict(cleanup, "dismissed").items():
        contradictions = as_number(count)
        if key in run.points and contradictions is not None and contradictions >= 1:
            finding = ("point_contradicted", (("calibration_point_id", run.points[key]),))
            found[finding] = (run.now_ms, "right", int(contradictions))
        else:
            lost += 1
    for (finding_type, things), (at_ms, answer, contradiction_count) in found.items():
        run.add(
            "accuracy_finding_answer",
            at_ms=at_ms,
            finding_type=finding_type,
            **dict(things),
            contradiction_count=contradiction_count,
            answer=answer,
        )
    if lost:
        run.notes.add(FIRST, "finding_answer", "answers_to_findings_omitted", old_value=lost)


def _old_answers(run: Run) -> list[tuple[int, str, str]]:
    """Each answer that still hides a finding: its time, the finding's key and the new word."""
    answers = []
    for vacuum in run.vacuums.values():
        stored = as_dict(as_dict(vacuum.data, "robot"), "found")
        for word, name in (("ignore", "ignored"), ("later", "later")):
            for key, at_s in as_dict(stored, name).items():
                at_ms = seconds_ms(at_s) or run.now_ms
                if word == "ignore" or run.now_ms - at_ms < LATER_MS:
                    answers.append((at_ms, key, word))
        for key, record in as_dict(stored, "done").items():
            answer = ANSWERS.get(str(dict_of(record).get("answer")), "")
            answers.append((seconds_ms(dict_of(record).get("ts")) or run.now_ms, key, answer))
    return answers


def _possible_findings(run: Run) -> dict[str, Finding]:
    """The key of each finding about a scanner or about two rooms."""
    found: dict[str, Finding] = {}
    for source, scanner_id in run.scanners.items():
        for word, finding_type in SCANNER_FINDINGS.items():
            found[_key(word, source)] = (finding_type, (("scanner_id", scanner_id),))
    for floor in {*run.house.floors, *run.house.other_floor_keys}:
        for (first, first_id), (second, second_id) in permutations(run.house.rooms.items(), 2):
            things = (("room_id", first_id), ("other_room_id", second_id))
            found[_key("cal_label", floor, first, second)] = ("points_in_other_room", things)
            if first < second:
                # The room with the smaller `id` is the first one here.
                low, high = sorted((first_id, second_id))
                found[_key("open_space", floor, first, second)] = (
                    "open_edge",
                    (("room_id", low), ("other_room_id", high)),
                )
    return found


def _key(*parts: Any) -> str:
    return "f_" + hashlib.sha1("|".join(map(str, parts)).encode(), usedforsecurity=False).hexdigest()[:10]
