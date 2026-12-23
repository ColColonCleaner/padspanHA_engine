# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The radio model's remake in a child process (fabric_worker.py), so that its pure-Python work holds no lock in Home
Assistant (Projects T0389 A186).

In an executor thread the remake competed with the event loop for Python's global interpreter lock, as the forest's
training did (rf_process.py). On the house's NAS it held a CPU for about 5 minutes; Home Assistant answered nothing,
and the Supervisor's watchdog restarted it after two missed checks. Each start made the model again about 4.5 minutes
later, so it stalled again about every 13 minutes. A child process has its own lock, and runs on another CPU core.

What the remake reads goes to the child as JSON on stdin, and its result comes back as JSON. The JSON work runs in
the executor: a few MB of it is no event-loop work.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from .fabric_work import site_to_dict

WORKER = Path(__file__).resolve().with_name("fabric_worker.py")
TIMEOUT_S = 1800.0          # one remake, at most: the NAS took about 5 minutes in a thread


class RemakeFailed(RuntimeError):
    """The child process gave no result: it could not start, it failed, or it ran out of time."""


def _request(points, site, geometry, readings, excluded, current, learn, floors=False) -> bytes:
    return json.dumps({"points": points, "site": site_to_dict(site), "geometry": geometry, "readings": readings,
                       "excluded": sorted(excluded or ()), "current": current, "learn": bool(learn),
                       "floors": bool(floors)},
                      separators=(",", ":")).encode("utf-8")


def _result(out: bytes) -> dict[str, Any]:
    got = json.loads(out.decode("utf-8"))
    if not isinstance(got, dict) or "kind" not in got:
        raise ValueError("no kind in the result")
    return got


async def work_in_process(engine, points: list[dict], site: Any, geometry: dict, readings: list[dict],
                          excluded: frozenset[str], current: str, learn: bool = False, floors: bool = False, *,
                          python: str | None = None,
                          timeout: float = TIMEOUT_S) -> dict[str, Any]:
    """fabric_work.work, run in a child process. Raises RemakeFailed when the child gives no result."""
    body = await engine.async_add_executor_job(_request, points, site, geometry, readings, excluded, current, learn,
                                              floors)
    try:
        proc = await asyncio.create_subprocess_exec(
            python or sys.executable, "-I", str(WORKER),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except (OSError, ValueError) as err:
        raise RemakeFailed(f"could not start the remake process: {err}") from err
    try:
        out, err_out = await asyncio.wait_for(proc.communicate(body), timeout)
    except BaseException:
        # A timeout, or Home Assistant stopping: the child goes with it.
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        raise
    if proc.returncode != 0:
        tail = err_out.decode("utf-8", "replace").strip().splitlines()[-3:]
        raise RemakeFailed(f"the remake process exited with {proc.returncode}: {' | '.join(tail)}")
    try:
        return await engine.async_add_executor_job(_result, out)
    except (ValueError, KeyError, TypeError) as err:
        raise RemakeFailed(f"the remake process returned no result: {err}") from err
