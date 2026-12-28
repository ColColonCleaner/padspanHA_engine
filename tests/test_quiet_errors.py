# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Errors handled quietly are counted (quiet_errors.py).

A handler that catches everything and carries on says so in one line, so the
ones that really fire can be found. This file holds:

- the helper: it counts by site, keeps the last error in memory, is bounded
  and never raises;
- the source: every site name is a fixed word, used once, and listed in SITES;
- the hot path: the poll, the smoothing and the advertisement callback count
  with a dict increment and nothing else;
- the ratchet: no new catch-all that discards its error without counting it;
- where the counts go: an administrator's Diagnostics (with the error text)
  and the opt-in usage report (site names and numbers only).

The case of the command `quiet_errors`, which runs in the engine, is in tests/engine/test_ws_diagnostics.py. The cases
of the helper are in tests/engine/test_quiet_errors.py. The cases of the hot path are in
tests/engine/test_quiet_error_sites.py, by a run. The linter holds the form of a counting line and the ratchet
(pyproject.toml). The part quiet-sites of tools/conversion/static_checks.py holds the fixed site names and the list
SITES on each file of the product. This file keeps where the counts go, which the bridge's report and the bridge's
handlers hold.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from custom_components.padspan_ha import quiet_errors as Q
from custom_components.padspan_ha import telemetry as T
from tests.test_telemetry import _hass

_ROOT = Path(__file__).resolve().parents[1]
_CC = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"


# ── the source ───────────────────────────────────────────────────────────────

def test_every_site_name_may_go_in_the_report():
    """The report refuses identifier shapes in keys too (an entity id, a MAC)."""
    names = sorted(Q.SITES)
    for i in range(0, len(names), Q.REPORT_SITES):
        T.assert_shareable({"health": {"quiet_errors": {n: 1 for n in names[i:i + Q.REPORT_SITES]}}})


# ── where the counts go ──────────────────────────────────────────────────────

def test_the_error_text_is_for_administrators_and_the_command_is_registered():
    tree = ast.parse((_CC / "ws_diagnostics.py").read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "ws_quiet_errors")
    assert [ast.unparse(d) for d in fn.decorator_list] == [
        "websocket_api.websocket_command({'type': 'padspan_ha/quiet_errors'})",
        "websocket_api.require_admin", "websocket_api.async_response"]
    assert "websocket_api.async_register_command(hass, ws_quiet_errors)" in (_CC / "websocket.py").read_text(encoding="utf-8")


def test_the_panel_draws_them_for_an_administrator_and_keeps_them_out_of_the_support_report():
    """RUN (tests/js/quiet_errors_card.mjs): an administrator's card only, asked for once and drawn with each site's
    last error; the report to send holds none of it; not asked for in Sample mode, except on the website demo. A
    mutant without the admin gate, the sample gate or the demo exception, or with the errors in the report, fails a
    case (T0389)."""
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    root = Path(__file__).resolve().parents[1]
    r = subprocess.run([node, str(root / "tests" / "js" / "quiet_errors_card.mjs"), str(root).replace("\\", "/")],
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert not out["failures"], json.dumps(out["failures"], indent=1)[:4000]
    assert out["cases"] == {"admin-only": True, "shown": True, "not-in-report": True, "sample": True, "demo": True}, out["cases"]


def test_the_usage_report_carries_the_site_counts_and_never_the_text(monkeypatch):
    h = _hass()
    a, b = "snapshot:areas", "presence:poll_interval"
    assert {a, b} <= Q.SITES
    Q.note(a, ValueError("Kitchen light.kitchen_valance 48:87:2D:9D:BC:88"))
    Q.COUNTS[b] += 2
    payload = T.build_payload(h)
    section = payload["health"]["quiet_errors"]
    assert section[a] == 1 and section[b] == 2
    # Building a report from this test's stand-in house trips a few handlers of
    # its own (a stand-in has no areas, no maps): they are counted and sent too.
    assert section == Q.report_counts() and len(section) > 2
    assert all(k in Q.SITES and isinstance(v, int) and not isinstance(v, bool) for k, v in section.items())
    T.assert_shareable(payload)
    assert "Kitchen" not in json.dumps(payload) and "kitchen_valance" not in json.dumps(payload)
    monkeypatch.setattr(Q, "report_counts", lambda consume=False: {})
    assert "quiet_errors" not in T.build_payload(h)["health"], "nothing fired: nothing sent"


def test_the_report_is_refused_with_anything_else_in_that_section():
    payload = T.build_payload(_hass())
    for bad in ({"kitchen": 1}, {"snapshot:areas": "Kitchen has no floor"}, ["snapshot:areas"]):
        payload["health"]["quiet_errors"] = bad
        with pytest.raises(ValueError, match="health.quiet_errors"):
            T.assert_shareable(payload)
    payload["health"]["quiet_errors"] = {"snapshot:areas": 3, Q.REPORT_MORE: 2}
    T.assert_shareable(payload)


def test_a_sent_report_takes_the_counts_and_a_failed_one_gives_them_back():
    h = _hass()
    T.build_payload(h)
    Q.reset()
    Q.note("snapshot:areas", ValueError("x"))
    taken = T._take_windows(h)
    assert "snapshot:areas" not in Q.report_counts(), "sent: the next report starts from none"
    Q.note("snapshot:areas", ValueError("x"))
    T._give_back_windows(h, taken)
    assert Q.report_counts()["snapshot:areas"] == 2, "not sent after all: both go with the next"
    T.reset_windows(h)
    assert "snapshot:areas" not in Q.report_counts(), "opting in starts the window"


def test_a_report_too_full_gives_up_these_counts_first(monkeypatch):
    """They ride only when there is room: no preset and no usage counter is given up for them."""
    h = _hass()
    Q.note("snapshot:areas", ValueError("x"))
    full = T.build_payload(h)
    assert "quiet_errors" in full["health"] and full["presets"]
    without = dict(full, health={k: v for k, v in full["health"].items() if k != "quiet_errors"})
    monkeypatch.setattr(T, "_MAX_BYTES", len(json.dumps(without)) + 5)
    small = T.build_payload(h)
    assert "quiet_errors" not in small["health"]
    assert small["usage"] == full["usage"] and small["presets"] == full["presets"]
    assert "usage_dropped" not in small["health"]


def test_the_readme_lists_the_section():
    readme = (_ROOT / "README.md").read_text(encoding="utf-8")
    if readme.startswith("# PadSpan Bright"):
        pytest.skip("the Bright derivation has its own README")
    assert "also in `health`, `quiet_errors`:" in readme and "Never the error's text" in readme
    assert "`hw` / `perf` / `runs` / `quiet_errors` that is not on their fixed lists" in readme
