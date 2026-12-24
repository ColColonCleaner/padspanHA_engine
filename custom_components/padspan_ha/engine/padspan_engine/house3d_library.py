# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""What this house shared to the furniture library, kept through a restore: the engine's part of the legacy module
`house3d_library.py`.

The 3D file's restore, its restore of a file that was absent, a factory reset and a Bright import keep this house's
submissions and its prefix from the live file (house3d_store.async_restore_data, async_restore_absent). That rule
reads the 3D file alone, so it moves with the store. So does the form of the 3D file that a browser may see, with
no owner token (without_tokens), which the engine's commands of the 3D house send. The legacy file keeps the rest:
the calls to the library's server, the checks of a share and the writes of the library section.
"""
from __future__ import annotations

import copy
from typing import Any

from .house3d_store import writable

_CARRIED = ("submissions", "prefix")


def carried_over(live: Any, into: Any) -> Any:
    """`into` — the 3D file a restore, "Remove everything", a factory reset or
    a Bright import is about to write — with what this house shared kept from
    the `live` file: its submissions (their owner tokens are the only way to
    withdraw them) and its prefix. Like a tester sign-up (tester.carried_over)
    they are not house configuration: losing them would leave pieces in the
    library that nobody can withdraw, and an older file must not bring back
    one withdrawn since, so the live ones win. A share still waiting is not
    sent after it (none is kept): it may be one withdrawn since, and a reset
    is no time to send anything new; its submission stays, to withdraw. A
    newer PadSpan's file is left as it is."""
    if not isinstance(into, dict) or not writable(into):
        return into
    lib = live.get("library") if isinstance(live, dict) else None
    keep = {k: copy.deepcopy(lib[k]) for k in _CARRIED if isinstance(lib, dict) and lib.get(k)}
    if not keep:
        return into
    mine = into.get("library") if isinstance(into.get("library"), dict) else {}
    return {**into, "library": {**{k: v for k, v in mine.items() if k not in _CARRIED}, **keep, "pending_shares": []}}


def without_tokens(data: Any) -> Any:
    """The 3D file as a browser may see it (house3d_get, house3d_edit): each
    submission without its owner token. The token stays in the file; only
    this house's withdraw and share send it, and only to the library."""
    lib = data.get("library") if isinstance(data, dict) else None
    subs = lib.get("submissions") if isinstance(lib, dict) else None
    if not isinstance(subs, dict):
        return data
    return {**data, "library": {**lib, "submissions": {
        k: {kk: vv for kk, vv in v.items() if kk != "owner_token"} if isinstance(v, dict) else v
        for k, v in subs.items()}}}
