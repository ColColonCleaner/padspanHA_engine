# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's part of the legacy rule `trial_state_kept` (settings_store.seen_state_kept), and the legacy files of
the PadSpan Bright import after the engine took its part.

The cases of seen_state_kept came from the legacy cases of trial_state_kept on an engine key: tests/test_conversion.py,
tests/test_tips.py, tests/test_addon_insights.py, tests/test_boxing_day.py, tests/test_c4local.py,
tests/test_free_basics_dec1.py, tests/test_launch_price_card.py and tests/test_pro_invite.py. Each legacy case keeps
its lines for the bridge's keys and for the schemas.

The legacy settings_store.py imports Home Assistant, so a case here reads the legacy trial_state_kept by its syntax
tree, and runs it from its own source with the engine's seen_state_kept.
"""
from __future__ import annotations

import ast
import time
from pathlib import Path
from typing import Any

import pytest

from padspan_engine import settings_store as SS

_ROOT = Path(__file__).resolve().parents[2]
_LEGACY = _ROOT / "custom_components" / "padspan_ha"
_FLAGS = ("trial_nudge_done", "tester_nudge_done", "launch_card_done", "lifetime_card_done", "addon_sale_card_done",
          "boxing_day_card_done", "house3d_free_card_done", "c4local_offer_done")
_ENGINE_KEYS = (*_FLAGS, "tips_state", "tips_enabled", "whatsnew_seen_version")
_NONE_DONE = {flag: False for flag in _FLAGS}


# ── seen_state_kept ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("flag", _FLAGS)
def test_each_card_flag_answered_on_either_side_stays_answered(flag) -> None:
    k = SS.seen_state_kept
    assert k({flag: True}, {flag: False})[flag] is True and k({}, {flag: True})[flag] is True
    assert k({flag: True})[flag] is True and k({}, {})[flag] is False


def test_with_nothing_on_either_side_only_the_card_flags_are_said() -> None:
    """From tests/test_conversion.py::test_trial_state_kept_takes_an_answer_from_either_side_and_the_earliest_sighting:
    nothing invented, and a bridge key on either side changes nothing here."""
    k = SS.seen_state_kept
    assert k({}, {}) == _NONE_DONE and list(k({}, {})) == list(_FLAGS)
    for bad in (0, -5, None, "yesterday", True):
        assert k({"first_seen_ts": bad}, None) == _NONE_DONE, bad
    assert k({"first_seen_ts": 2_000.0, "trial_end_week_done": True, "license_trial_had": True},
             {"addon_report_seen": {"licence": "addon"}}) == _NONE_DONE


def test_a_restore_keeps_the_later_whats_new_version() -> None:
    """Re-review 2026-09-28: a restore took whatsnew_seen_version from the
    backup, so the update banner (and its one-time trial line) showed again
    although nothing new had been installed."""
    k = SS.seen_state_kept
    assert k({"whatsnew_seen_version": "0.38.89"}, {"whatsnew_seen_version": "0.38.80"})["whatsnew_seen_version"] == "0.38.89"
    assert k({"whatsnew_seen_version": "0.38.9"}, {"whatsnew_seen_version": "0.38.100"})["whatsnew_seen_version"] == "0.38.100"
    assert k({"whatsnew_seen_version": "0.38.89"}, {})["whatsnew_seen_version"] == "0.38.89"
    assert "whatsnew_seen_version" not in k({"whatsnew_seen_version": "garbage"}, {"whatsnew_seen_version": None})


def test_a_restore_or_a_reset_keeps_the_tips() -> None:
    """From tests/test_tips.py::test_a_restore_or_a_reset_keeps_the_tips."""
    now = time.time()
    live = {"tips_enabled": False, "tips_state": {"seen": {"audio": now - 5 * 86400}, "dismissed": ["edgecut"], "last_shown": now - 5 * 86400}}
    backup = {"tips_enabled": True, "tips_state": {"seen": {"audio": now - 50 * 86400, "showcase": now - 40 * 86400}, "used": ["themes"],
                                                   "last_shown": now - 40 * 86400}}
    kept = SS.seen_state_kept(live, backup)
    assert kept["tips_enabled"] is False, "No more tips stays"
    st = kept["tips_state"]
    assert set(st["seen"]) == {"audio", "showcase"} and st["seen"]["audio"] == int(now - 50 * 86400), "seen merged, the earliest time"
    assert st["dismissed"] == ["edgecut"] and st["used"] == ["themes"] and st["last_shown"] == int(now - 5 * 86400)
    reset = SS.seen_state_kept(live)                     # a factory reset: the live side alone
    assert reset["tips_enabled"] is False and reset["tips_state"]["seen"] == {"audio": int(now - 5 * 86400)}
    assert "tips_state" not in SS.seen_state_kept({}, {}) and "tips_enabled" not in SS.seen_state_kept({}, {})
    assert SS.seen_state_kept({"tips_enabled": True}, {"tips_enabled": False})["tips_enabled"] is True, "the live choice wins"
    assert SS.seen_state_kept({}, {"tips_enabled": False})["tips_enabled"] is False, "the other side's where the live has none"


def test_the_keys_come_in_the_order_that_the_legacy_function_reads() -> None:
    full = {"tips_state": {"dismissed": ["edgecut"]}, "tips_enabled": True, "whatsnew_seen_version": "0.38.1"}
    assert list(SS.seen_state_kept(full, {})) == list(_ENGINE_KEYS)
    assert SS.SEEN_TIPS_KEYS == ("tips_state", "tips_enabled") and SS.SEEN_VERSION_KEY == "whatsnew_seen_version"


# ── the legacy trial_state_kept ──────────────────────────────────────────────

def _legacy_settings_nodes() -> dict[str, ast.stmt]:
    tree = ast.parse((_LEGACY / "settings_store.py").read_text(encoding="utf-8"))
    out: dict[str, ast.stmt] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out[node.name] = node
        elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            out[node.targets[0].id] = node
    return out


def test_the_legacy_trial_state_kept_names_no_engine_key_and_calls_seen_state_kept() -> None:
    node = _legacy_settings_nodes()["trial_state_kept"]
    texts = {n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    assert not texts & set(_ENGINE_KEYS), sorted(texts & set(_ENGINE_KEYS))
    calls = {ast.unparse(n.func) for n in ast.walk(node) if isinstance(n, ast.Call)}
    assert "seen_state_kept" in calls


def _legacy_trial_state_kept():
    """The legacy trial_state_kept, run from its own source with the engine's names that the legacy file imports."""
    nodes = _legacy_settings_nodes()
    module = ast.Module(body=[nodes[name] for name in ("_REFUSED_KEYS_MAX", "refused_keys_merged", "trial_had", "trial_state_kept")],
                        type_ignores=[])
    space: dict[str, Any] = {"Any": Any, "seen_state_kept": SS.seen_state_kept, "SEEN_TIPS_KEYS": SS.SEEN_TIPS_KEYS,
                             "SEEN_VERSION_KEY": SS.SEEN_VERSION_KEY}
    exec(compile(module, "legacy settings_store.py", "exec"), space)  # noqa: S102 - the product's own source
    return space["trial_state_kept"]


def test_the_legacy_trial_state_kept_keeps_its_keys_and_their_order() -> None:
    k = _legacy_trial_state_kept()
    live = {"trial_nudge_done": True, "trial_end_day_done": True, "license_trial_had": True,
            "license_refused_keys": ["a" * 64], "tips_state": {"dismissed": ["edgecut"]}, "tips_enabled": False,
            "addon_report_seen": {"licence": "addon"}, "first_seen_ts": 2_000.0, "whatsnew_seen_version": "0.38.89"}
    other = {"c4local_offer_done": True, "first_seen_ts": 1_000.0, "tips_enabled": True, "whatsnew_seen_version": "0.38.100"}
    out = k(live, other)
    assert list(out) == [*_FLAGS, "trial_end_week_done", "trial_end_day_done", "trial_end_no_thanks", "license_trial_had",
                         "license_refused_keys", "tips_state", "tips_enabled", "addon_report_seen", "first_seen_ts",
                         "whatsnew_seen_version"]
    assert out["trial_nudge_done"] and out["c4local_offer_done"] and out["trial_end_day_done"] and not out["trial_end_week_done"]
    assert out["tips_enabled"] is False and out["first_seen_ts"] == 1_000.0 and out["whatsnew_seen_version"] == "0.38.100"
    assert k({}, {}) == {**_NONE_DONE, "trial_end_week_done": False, "trial_end_day_done": False, "trial_end_no_thanks": False}


# ── the legacy files of the import ───────────────────────────────────────────

def _functions(path: Path) -> dict[str, ast.AST]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {node.name: node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def _body_without_docstring(node) -> list[str]:
    body = list(node.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    return [ast.unparse(s) for s in body]


def test_the_legacy_status_handler_keeps_its_decorators_and_forwards() -> None:
    node = _functions(_LEGACY / "ws_bright_import.py")["ws_bright_import_status"]
    assert [ast.unparse(d) for d in node.decorator_list] == [
        "websocket_api.websocket_command({'type': 'padspan_ha/bright_import_status'})", "websocket_api.async_response"]
    assert ast.get_docstring(node)
    assert _body_without_docstring(node) == ["await forward(hass, connection, msg)"]


def test_the_legacy_import_handler_holds_its_own_body() -> None:
    node = _functions(_LEGACY / "ws_bright_import.py")["ws_bright_import"]
    assert "websocket_api.require_admin" in [ast.unparse(d) for d in node.decorator_list]
    text = "\n".join(_body_without_docstring(node))
    assert "await forward(hass, connection, msg)" not in text
    assert "await _auto_backup(h, note, keys, mark_absent=True)" in text and "await async_import(hass, _backup)" in text
    assert "connection.send_error(msg['id'], res.get('error', 'import_failed'), res.get('message', 'Import failed'))" in text


def test_the_legacy_file_imports_each_moved_name_from_the_engines_file() -> None:
    path = _LEGACY / "bright_import.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported = {alias.name for node in tree.body if isinstance(node, ast.ImportFrom)
                and node.module == "engine.padspan_engine.bright_import" for alias in node.names}
    moved = {"BRIGHT_DOMAIN", "DONE_KEY", "HOUSE_STORES", "_read_store_file", "target_contents"}
    assert imported == moved
    defined = set(_functions(path)) | {t.id for node in tree.body if isinstance(node, ast.Assign) for t in node.targets
                                       if isinstance(t, ast.Name)}
    assert not defined & moved and "async_status" not in defined
    assert {"_LICENCE_KEYS", "async_import", "bright_files", "_live", "_live_house3d", "_storage_dir"} <= defined
