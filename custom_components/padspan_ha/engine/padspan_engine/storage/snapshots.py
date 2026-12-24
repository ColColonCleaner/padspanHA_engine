# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The automatic snapshots of the engine's database (CONVERSION_PLAN.md, section 8).

A snapshot is a whole copy of the database at one moment, as one compressed
file in the folder `snapshots` of the engine's data folder. The engine writes
one every 30 minutes when the database changed, after each import of legacy
data, and before a change that it cannot undo. A snapshot is what the engine
restores when its database fails the check at a start.

How a snapshot is written. SQLite's `VACUUM INTO` writes a consistent copy of
a live database into a new file, and it changes nothing in the original
(https://www.sqlite.org/lang_vacuum.html, section 2.1). It fails on a
connection with an open transaction, so it runs on a connection of its own,
which is read-only. The copy is then compressed with gzip. Both steps write a
file with the ending `.part`, and a finished file gets its name by a rename, so
a stop of the engine leaves no half snapshot under a snapshot's name.

What stays. The newest 12 snapshots, the newest one of each of the last 7
days, and the newest one of each of the last 4 weeks. The snapshots together
stay under 1GB and under 10% of the disk's free space: the oldest go first,
and the newest one always stays.

A snapshot's name holds its time in UTC and its reason:
`padspan-20260102-030405-auto.db.gz`. The retention reads the time from the
name, because a copy of a file changes the file's own time.
"""
from __future__ import annotations

import gzip
import os
import re
import shutil
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

FOLDER = "snapshots"
INTERVAL_S = 30 * 60
KEEP_NEWEST = 12
KEEP_DAYS = 7
KEEP_WEEKS = 4
MAX_BYTES = 1024 ** 3
MAX_SHARE_OF_FREE = 0.10
# The reasons: the 30 minute timer, an import of legacy data, a change that the engine cannot undo, and Home
# Assistant's backup.
REASONS = ("auto", "import", "upgrade", "backup")
NAME = re.compile(r"^padspan-(\d{8}-\d{6})-([a-z]+)\.db\.gz$")
PART = ".part"
_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class Snapshot:
    path: Path
    time: float                 # the moment of the snapshot, as seconds since the epoch
    reason: str
    size: int

    @property
    def name(self) -> str:
        return self.path.name


def _name(moment: float, reason: str) -> str:
    return f"padspan-{datetime.fromtimestamp(moment, timezone.utc):%Y%m%d-%H%M%S}-{reason}.db.gz"


def list_snapshots(folder: Path) -> list[Snapshot]:
    """Each finished snapshot of the folder, the newest first. A file with another name is no snapshot."""
    found = []
    if folder.is_dir():
        for path in folder.iterdir():
            match = NAME.match(path.name)
            if not match or not path.is_file():
                continue
            moment = datetime.strptime(match.group(1), "%Y%m%d-%H%M%S").replace(tzinfo=timezone.utc).timestamp()
            found.append(Snapshot(path=path, time=moment, reason=match.group(2), size=path.stat().st_size))
    return sorted(found, key=lambda snapshot: (snapshot.time, snapshot.name), reverse=True)


def write(database_path: Path, folder: Path, reason: str, now: float | None = None) -> Snapshot:
    """Writes one snapshot of the database file, and gives it. Blocking: the engine runs it on a worker thread.

    Two snapshots in one second get the same name, so the second one waits for the next second's name.
    """
    if reason not in REASONS:
        raise ValueError(f"no reason of a snapshot: {reason}")
    folder.mkdir(parents=True, exist_ok=True)
    moment = float(int(time.time() if now is None else now))
    while (folder / _name(moment, reason)).exists():
        moment += 1.0
    target = folder / _name(moment, reason)
    copy = folder / (target.name[: -len(".gz")] + PART)
    packed = folder / (target.name + PART)
    for stale in (copy, packed):
        stale.unlink(missing_ok=True)       # VACUUM INTO refuses a file that holds data
    try:
        source = sqlite3.connect(f"{database_path.resolve().as_uri()}?mode=ro", uri=True, isolation_level=None)
        try:
            source.execute("VACUUM INTO ?", (str(copy),))
        finally:
            source.close()
        with open(copy, "rb") as plain, gzip.open(packed, "wb", compresslevel=6) as out:
            shutil.copyfileobj(plain, out, _CHUNK)
        os.replace(packed, target)
    finally:
        copy.unlink(missing_ok=True)
        packed.unlink(missing_ok=True)
    return Snapshot(path=target, time=moment, reason=reason, size=target.stat().st_size)


def restore_to(snapshot: Path, target: Path) -> None:
    """Writes the database of a snapshot to a new file. The target must not exist: a restore never writes over a
    database."""
    if target.exists():
        raise FileExistsError(f"the target of a restore exists: {target.name}")
    part = target.with_name(target.name + PART)
    try:
        with gzip.open(snapshot, "rb") as packed, open(part, "wb") as out:
            shutil.copyfileobj(packed, out, _CHUNK)
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)


def kept(snapshots: list[Snapshot], now: float) -> set[Path]:
    """The snapshots that the retention keeps by their age: the newest 12, the newest of each of the last 7 days,
    and the newest of each of the last 4 weeks. A day and a week are UTC's."""
    newest_first = sorted(snapshots, key=lambda snapshot: (snapshot.time, snapshot.name), reverse=True)
    keep = {snapshot.path for snapshot in newest_first[:KEEP_NEWEST]}
    today = datetime.fromtimestamp(now, timezone.utc).date()
    days: set = set()
    weeks: set = set()
    for snapshot in newest_first:
        day = datetime.fromtimestamp(snapshot.time, timezone.utc).date()
        if timedelta(0) <= today - day < timedelta(days=KEEP_DAYS) and day not in days:
            days.add(day)
            keep.add(snapshot.path)
        week = day.isocalendar()[:2]
        if timedelta(0) <= today - day < timedelta(weeks=KEEP_WEEKS) and week not in weeks:
            weeks.add(week)
            keep.add(snapshot.path)
    return keep


def prune(folder: Path, now: float | None = None, free_bytes: int | None = None) -> list[Path]:
    """Removes each snapshot that the retention does not keep, then the oldest ones while the snapshots together
    are over their size limit. The newest snapshot always stays. Gives the removed files.

    It also removes each `.part` file, which a stop of the engine left behind.
    """
    moment = time.time() if now is None else now
    removed: list[Path] = []
    if not folder.is_dir():
        return removed
    for path in folder.iterdir():
        if path.name.endswith(PART) and path.is_file():
            path.unlink(missing_ok=True)
    snapshots = list_snapshots(folder)
    keep = kept(snapshots, moment)
    staying = []
    for snapshot in snapshots:
        if snapshot.path in keep:
            staying.append(snapshot)
        else:
            snapshot.path.unlink(missing_ok=True)
            removed.append(snapshot.path)
    free = shutil.disk_usage(folder).free if free_bytes is None else free_bytes
    limit = min(MAX_BYTES, int(free * MAX_SHARE_OF_FREE))
    while len(staying) > 1 and sum(snapshot.size for snapshot in staying) > limit:
        oldest = staying.pop()
        oldest.path.unlink(missing_ok=True)
        removed.append(oldest.path)
    return removed


class Snapshots:
    """The engine's snapshots: where they are, and whether the database changed since the last one.

    `changes` is the engine's write connection. Its `total_changes` counts each row that the connection changed
    since it opened, so the same count as at the last snapshot means that the engine wrote nothing.
    """

    def __init__(self, changes: sqlite3.Connection, database_path: Path, folder: Path) -> None:
        self._changes = changes
        self.database_path = database_path
        self.folder = folder
        self._count_at_last: int | None = None
        self.last: Snapshot | None = None
        self.failed: str | None = None

    def changed(self) -> bool:
        """Whether the engine wrote to the database since the last snapshot of this run. True before the first one."""
        return self._count_at_last is None or self._changes.total_changes != self._count_at_last

    def _write(self, reason: str, now: float | None) -> tuple[Snapshot | None, str | None]:
        """The blocking part, for a worker thread: it opens a connection of its own and touches none of the
        engine's. Gives the snapshot, or None with the fault."""
        try:
            snapshot = write(self.database_path, self.folder, reason, now)
        except (OSError, sqlite3.Error, ValueError) as err:
            return None, f"{type(err).__name__}: {err}"
        try:
            prune(self.folder, now)
        except OSError as err:              # the snapshot is written, and the next one prunes again
            return snapshot, f"{type(err).__name__}: {err}"
        return snapshot, None

    async def take(self, engine, reason: str, now: float | None = None) -> Snapshot | None:
        """Writes a snapshot on the engine's worker thread and applies the retention. None when the snapshot failed:
        the fault is in `failed`, and the count stays, so the next timer tries again.

        The count is read on the engine's loop before the copy starts, because the write connection belongs to that
        thread. A write that lands while the copy runs counts as a change for the next snapshot.
        """
        count = self._changes.total_changes
        snapshot, self.failed = await engine.run_in_worker(self._write, reason, now)
        if snapshot is not None:
            self._count_at_last, self.last = count, snapshot
        return snapshot

    async def take_if_changed(self, engine, now: float | None = None) -> Snapshot | None:
        """The timer's snapshot: one when the database changed, and none when it did not."""
        return await self.take(engine, "auto", now) if self.changed() else None

    def told(self) -> dict:
        """What the engine's info command gives, from memory, with no read of the folder: the last snapshot of this
        run, the last fault, and whether the engine wrote since the last snapshot."""
        return {"last": self.last.name if self.last is not None else None, "failed": self.failed, "changed": self.changed()}

    def as_dict(self) -> dict:
        found = list_snapshots(self.folder)
        return {"count": len(found), "bytes": sum(snapshot.size for snapshot in found),
                "last": self.last.name if self.last is not None else None, "failed": self.failed}
