# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The sites of the errors that are handled quietly (quiet_errors.py), on each file of the product.

A handler that catches everything and carries on says so in one line, so the
ones that really fire can be found:

- the source: every site name is used once, and listed in SITES;
- the hot path, by a run: a fault in the poll, the smoothing or the
  advertisement callback adds one to its count and keeps nothing else.

The linter holds the form of a counting line and of a handler that catches
everything (pyproject.toml, INT001 to INT003, S110 and S112).

Each case came from the legacy file tests/test_quiet_errors.py, which scanned the integration's folder. The scan here
reads each Python file of the product (tests/product_source.py): the integration's files and each file of the engine
package. A handler that moved into the engine package stays under each rule.
"""

from __future__ import annotations

import ast
import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from padspan_engine import bluetooth_live, presence_coordinator
from padspan_engine import quiet_errors as Q
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from tests import product_source
from tests.engine.test_poll_room_and_presence_fixes import _House


# ── the source ───────────────────────────────────────────────────────────────

def _modules():
    for f in product_source.python_files():
        if f.name != "quiet_errors.py":
            yield f, ast.parse(f.read_text(encoding="utf-8"))


def _site_of(node: ast.AST) -> ast.expr | None:
    """The site argument of a counting line, or None for any other node."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_quiet_error":
        return node.args[0] if node.args else ast.Constant(value=None)
    if (isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Subscript)
            and isinstance(node.target.value, ast.Name) and node.target.value.id == "_QUIET_COUNTS"):
        return node.target.slice
    return None


def _sites_in_source() -> list[tuple[str, int, ast.expr]]:
    return [(product_source.product_name(f), n.lineno, s) for f, tree in _modules() for n in ast.walk(tree)
            if (s := _site_of(n)) is not None]


# The engine's start (start.py) does what the legacy setup did for the stores and the feed, and its handlers keep the
# legacy site names. The integration's `__init__.py` keeps the legacy setup until Phase 3 writes the bridge's setup, so
# each of these sites stands once in each of the two files until then.
IN_THE_START_AND_IN_THE_LEGACY_SETUP = frozenset({
    "setup:auto_points", "setup:feeds_bluetooth", "setup:init_model", "setup:room_walk_default", "setup:unload_capture"})
THE_TWO_SETUPS = ["__init__.py", "engine/padspan_engine/start.py"]
# An engine command keeps the site names of its legacy handler's body. The legacy file keeps that body whole until
# Phase 3 writes the bridge's part of the handler, so each of these sites stands once in each of its two files until
# then. A row leaves this table when its legacy body is cut to the bridge's part.
IN_AN_ENGINE_FILE_AND_IN_ITS_LEGACY_FILE = {
    "bright_import:import": ["bright_import.py", "engine/padspan_engine/bright_import.py"],
    **{f"ws_settings:{site}": ["engine/padspan_engine/ws_settings.py", "ws_settings.py"] for site in (
        "set_excluded_scanners", "set_follow_auto_label", "set_followed_ble", "set_followed_old",
        "set_followed_removed", "set_positioning_algorithm", "strip_ignored")},
    # The Tasmota feed asks for a device's list in its engine form through the request `tasmota_list_request`, and
    # the legacy class keeps its own form with the MQTT publish until Phase 3 writes the bridge's handler of that
    # request.
    "tasmota_ble:maybe_request": ["engine/padspan_engine/tasmota_ble.py", "tasmota_ble.py"],
    # The topic `people` keeps the site of the slim copy in the legacy read `live_snapshot`, which a topic replaces in
    # Phase 3.
    "snapshot:ws_slim": ["engine/padspan_engine/topics.py", "snapshot_builder.py"],
}
# Six sites of the legacy build have no handler now. Each one stood in legacy code that read Home Assistant's Bluetooth
# API or its config entries: the receiver's ESPHome version and the callback registration of `bluetooth_live.py`, and
# the status of `private_ble_resolver.py`. The engine's part of each module takes that data from the bridge's inputs.
# Phase 3 writes the bridge's feed: each site then has a handler again, or it leaves SITES and this table.
WAITS_FOR_THE_BRIDGES_FEED = frozenset({
    "ble:esphome_version_entries", "ble:esphome_version_manager", "ble:register_cb", "ble:setup_callbacks",
    "resolver:status_mobile_app", "resolver:status_private_ble"})


def test_the_listed_sites_are_exactly_the_ones_in_the_source():
    found = _sites_in_source()
    names = [s.value for _f, _l, s in found]
    files_of: dict[str, list[str]] = {}
    for fname, _line, s in found:
        files_of.setdefault(s.value, []).append(fname)
    in_both = {n for n, files in files_of.items() if sorted(files) == THE_TWO_SETUPS}
    assert in_both == IN_THE_START_AND_IN_THE_LEGACY_SETUP, "the sites of the two setups changed: read each one"
    kept_whole = {n for n, files in IN_AN_ENGINE_FILE_AND_IN_ITS_LEGACY_FILE.items() if sorted(files_of.get(n, [])) == files}
    assert kept_whole == set(IN_AN_ENGINE_FILE_AND_IN_ITS_LEGACY_FILE), "the sites of a legacy body that stays whole changed: read each one"
    twice = sorted({n for n in names if names.count(n) > 1} - in_both - kept_whole)
    assert not twice, f"each handler has its own site name; used more than once: {twice}"
    assert sorted(set(names) - Q.SITES) == [], "add these to SITES in quiet_errors.py"
    assert sorted(WAITS_FOR_THE_BRIDGES_FEED & set(names)) == [], "a handler uses these again: take them out of the table"
    assert sorted(Q.SITES - set(names) - WAITS_FOR_THE_BRIDGES_FEED) == [], "no handler uses these any more: take them out of SITES"
    assert len(Q.SITES) < Q.MAX_SITES and Q.OVERFLOW not in Q.SITES and Q.REPORT_MORE not in Q.SITES


# ── the hot path ─────────────────────────────────────────────────────────────

class _BrokenAdvert:
    """An advertisement whose source cannot be read."""

    address = "02:00:00:5A:5A:01"

    @property
    def source(self):
        raise RuntimeError("a made-up fault")


def _poll_with_a_fault() -> None:
    house = _House()
    try:
        house.coord.engine.data[DOMAIN][DATA_SETTINGS].data["presence_poll_interval_s"] = "no number"
        house.poll({})
    finally:
        house.close()


def _smooth_with_a_fault() -> None:
    engine = MagicMock()
    engine.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data={"kalman_q": "no number"})}}
    coord = presence_coordinator.PresenceCoordinator(engine)
    coord._pending_room_changes = []
    coord._smooth_room("k", "k", {"k": {"den_radio": -60.0}}, {"den_radio": "Den"})


def _advert_with_a_fault() -> None:
    bluetooth_live.BluetoothLive(MagicMock())._on_adv(_BrokenAdvert())


def _record_with_a_fault() -> None:
    record = bluetooth_live._service_info_to_record(SimpleNamespace(
        address="02:00:00:5A:5A:01", source="den_radio", rssi=-60, manufacturer_data=7))
    assert record["address"] == "02:00:00:5A:5A:01" and record["manufacturer_data"] == {}


@pytest.mark.parametrize("site, run", [
    ("presence:poll_interval", _poll_with_a_fault), ("presence:smooth_kalman_settings", _smooth_with_a_fault),
    ("ble:on_adv", _advert_with_a_fault), ("ble:record_manufacturer", _record_with_a_fault)])
def test_a_fault_on_the_hot_path_adds_one_to_its_count_and_nothing_else(site, run, caplog):
    """The poll, the smoothing, the advertisement callback and its record each go on after a fault. The helper `note`
    also keeps the error's text and its time, which costs more. On the hot path only the count changes."""
    assert site not in Q.COUNTS, "a name never counted before must not raise"
    with caplog.at_level(logging.INFO):
        run()
    kept = {row["site"]: row for row in Q.listing()}
    assert kept[site] == {"site": site, "count": 1, "type": "", "text": "", "at": None}
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING] == []
