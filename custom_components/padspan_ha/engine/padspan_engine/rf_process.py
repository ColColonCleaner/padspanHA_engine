# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Train the random forest in a child process (rf_worker.py), so that its pure-Python training holds no lock in
Home Assistant (Projects T0389, T0395).

In an executor thread the training competed with the event loop for Python's global interpreter lock. Each I/O call
the loop made gave the lock up, and each time it could wait out the thread's switch interval to get it back. On the
house's NAS, with 1,395 calibration points, Home Assistant answered nothing for about 3 minutes, about every 20
minutes (T0395 A055). A child process has its own lock, and runs on another CPU core.

The points go to the child as JSON on stdin, and the forest comes back as JSON (RandomForestLocator.to_dict). The
JSON work runs in the executor: a few MB of it is no event-loop work.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from .random_forest import RandomForestLocator

WORKER = Path(__file__).resolve().with_name("rf_worker.py")
TIMEOUT_S = 1800.0          # one training, at most: the NAS took about 3 minutes on 1,395 points


class TrainingFailed(RuntimeError):
    """The child process did not return a forest: it could not start, it failed, or it ran out of time."""


def _request(points: list[dict[str, Any]], excluded) -> bytes:
    return json.dumps({"points": points, "excluded": sorted(excluded or ())}, separators=(",", ":")).encode("utf-8")


def _forest(out: bytes, points: list[dict[str, Any]]) -> RandomForestLocator:
    return RandomForestLocator.from_dict(json.loads(out.decode("utf-8")), points)


async def train_in_process(engine, points: list[dict[str, Any]], excluded, *, python: str | None = None,
                           timeout: float = TIMEOUT_S) -> RandomForestLocator:
    """The forest trained on `points` in a child process. Raises TrainingFailed when the child gives none."""
    body = await engine.async_add_executor_job(_request, points, excluded)
    try:
        proc = await asyncio.create_subprocess_exec(
            python or sys.executable, "-I", str(WORKER),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except (OSError, ValueError) as err:
        raise TrainingFailed(f"could not start the training process: {err}") from err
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
        raise TrainingFailed(f"the training process exited with {proc.returncode}: {' | '.join(tail)}")
    try:
        return await engine.async_add_executor_job(_forest, out, points)
    except (ValueError, KeyError, TypeError) as err:
        raise TrainingFailed(f"the training process returned no forest: {err}") from err
