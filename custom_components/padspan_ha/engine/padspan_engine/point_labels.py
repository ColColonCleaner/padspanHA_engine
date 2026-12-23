# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Who made a calibration point, from its label. Standard library only, so the radio model's remake can run in a
child process that imports no part of Home Assistant (fabric_worker.py, Projects T0389). calibration_store.py hands
these on under the same names.

The owner, 2026-11-24: robot points are automatic, not hand-placed. A pinned beacon's automatic points read
"[auto] …" (presence_coordinator); a robot vacuum run's "[robot] <run> …" (vacuum_run.py). Both are PadSpan's, not
the owner's own. Only the beacon's are housekeeping's to cap, prune or replace: a run's points leave through that
run's Undo and nothing else.
"""

from __future__ import annotations

from typing import Any

AUTO_LABEL = "[auto]"
ROBOT_LABEL = "[robot]"


def is_owner_point(label: Any) -> bool:
    """A point the owner collected: neither a pinned beacon's [auto] nor a robot run's [robot]."""
    s = str(label or "")
    return not (s.startswith(AUTO_LABEL) or s.startswith(ROBOT_LABEL))


def is_robot_point(label: Any) -> bool:
    """A robot vacuum run's point: an exact spot, the robot's own (vacuum_findings.py reads only these)."""
    return str(label or "").startswith(ROBOT_LABEL)


def is_beacon_auto_point(label: Any) -> bool:
    """A pinned beacon's own automatic point: the only kind its caps and prunes may remove."""
    return str(label or "").startswith(AUTO_LABEL)
