# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The source rules of the errors that are handled quietly (quiet_errors.py), on each file of the product.

A handler that catches everything and carries on says so in one line, so the
ones that really fire can be found. This file holds the rules that read the
source:

- the helper imports nothing of PadSpan or of Home Assistant;
- the source: every site name is a fixed word, used once, and listed in SITES;
- the hot path: the poll, the smoothing and the advertisement callback count
  with a dict increment and nothing else;
- the ratchet: no new catch-all that discards its error without counting it.

Each case came from the legacy file tests/test_quiet_errors.py, which scanned the integration's folder. The scan here
reads each Python file of the product (tests/product_source.py): the integration's files and each file of the engine
package. A handler that moved into the engine package stays under each rule.
"""

from __future__ import annotations

import ast
import re

from padspan_engine import bluetooth_live, presence_coordinator
from padspan_engine import quiet_errors as Q
from tests import product_source

_SITE_RE = re.compile(r"[a-z][a-z0-9_]*:[a-z0-9_]+")
_LOUD = {"warning", "warn", "error", "exception", "critical"}

# Catch-all handlers that discard their error and do not count it. This number
# only goes down: count the error (or narrow the `except`) in any new handler.
UNMARKED_TODAY = 0


# ── the helper ───────────────────────────────────────────────────────────────

def test_the_helper_imports_nothing_from_padspan_or_home_assistant():
    tree = ast.parse(product_source.module_file("quiet_errors.py").read_text(encoding="utf-8"))
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            assert n.level == 0 and not (n.module or "").startswith("homeassistant"), ast.unparse(n)
        if isinstance(n, ast.Import):
            assert not any(a.name.startswith("homeassistant") for a in n.names), ast.unparse(n)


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


def test_every_site_is_a_fixed_name_written_in_the_source():
    found = _sites_in_source()
    assert len(found) > 50, "the scan found too few counting lines to mean anything"
    assert any(name.startswith("engine/padspan_engine/") for name, _l, _s in found), "the scan read no engine file"
    for fname, line, s in found:
        where = f"{fname}:{line}"
        assert isinstance(s, ast.Constant) and isinstance(s.value, str), \
            f"{where}: the site must be a plain string, never built from data"
        assert _SITE_RE.fullmatch(s.value) and len(s.value) <= 40, \
            f"{where}: {s.value!r} is not module:word (lower case, at most 40 characters)"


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

_HOT = {
    "presence_coordinator.py": ("_async_poll", "_smooth_room"),
    "bluetooth_live.py": ("_on_adv", "_service_info_to_record"),
}


def test_the_hot_path_counts_with_a_dict_increment_and_nothing_else():
    for fname, funcs in _HOT.items():
        seen = set()
        for path in product_source.module_files(fname):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for fn in ast.walk(tree):
                if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name in funcs:
                    seen.add(fn.name)
                    lines = [n for n in ast.walk(fn) if _site_of(n) is not None]
                    assert lines, f"{fname} {fn.name}: no counting line found"
                    for n in lines:
                        assert isinstance(n, ast.AugAssign) and isinstance(n.op, ast.Add) \
                            and isinstance(n.value, ast.Constant) and n.value.value == 1, \
                            f"{fname}:{n.lineno}: in {fn.name} the count is `_QUIET_COUNTS[site] += 1` and nothing else"
        assert seen == set(funcs), f"{fname}: not found: {sorted(set(funcs) - seen)}"
    assert bluetooth_live._QUIET_COUNTS is Q.COUNTS and presence_coordinator._QUIET_COUNTS is Q.COUNTS
    before = Q.COUNTS.get("presence:poll_interval", 0)
    Q.COUNTS["presence:poll_interval"] += 1          # a name never counted before must not raise
    assert Q.COUNTS["presence:poll_interval"] == before + 1


# ── the ratchet ──────────────────────────────────────────────────────────────

def _catches_everything(h: ast.ExceptHandler) -> bool:
    if h.type is None:
        return True
    types = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type]
    return any(isinstance(t, ast.Name) and t.id in ("Exception", "BaseException") for t in types)


def _discards_its_error(h: ast.ExceptHandler) -> bool:
    """It does not raise, does not log at warning or above, and does not hand
    the error on (a debug or info line is not handing it on: nobody sees it)."""
    nodes = [n for s in h.body for n in ast.walk(s)]
    if any(isinstance(n, ast.Raise) for n in nodes):
        return False
    logs = [n for n in nodes if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
    if any(n.func.attr in _LOUD for n in logs):
        return False
    if h.name is None:
        return True
    unseen = {id(x) for n in logs if n.func.attr in ("debug", "info") for x in ast.walk(n)}
    return not any(isinstance(n, ast.Name) and n.id == h.name and id(n) not in unseen for n in nodes)


def _quiet_handlers() -> list[tuple[str, int, bool]]:
    """(file, line, counted) for every catch-all handler that discards its error."""
    out = []
    for f, tree in _modules():
        for n in ast.walk(tree):
            if isinstance(n, ast.ExceptHandler) and _catches_everything(n) and _discards_its_error(n):
                # Its own line, not one inside a handler nested in it.
                counted = any(_site_of(s.value if isinstance(s, ast.Expr) else s) is not None for s in n.body)
                out.append((product_source.product_name(f), n.lineno, counted))
    return out


def test_no_new_catch_all_discards_its_error_uncounted():
    handlers = _quiet_handlers()
    assert len(handlers) > 300, "the scan found too few handlers to mean anything"
    unmarked = [f"{f}:{line}" for f, line, counted in handlers if not counted]
    assert len(unmarked) <= UNMARKED_TODAY, (
        f"{len(unmarked)} catch-all handlers discard their error without counting it "
        f"(the most allowed is {UNMARKED_TODAY}): {unmarked[:20]}. "
        "Either catch only the errors you expect (`except ValueError:`), or keep the catch-all and count it: "
        "add `_quiet_error(\"module:word\")` as the handler's first line "
        "(`from .quiet_errors import note as _quiet_error`) and add the name to SITES in quiet_errors.py."
    )
    assert len(unmarked) == UNMARKED_TODAY, \
        f"well done: only {len(unmarked)} are left uncounted. Lower UNMARKED_TODAY to {len(unmarked)} in this file."
