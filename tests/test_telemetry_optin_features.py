"""The opt-in usage report's counts for the features of 2026-12-20 (owner: "Make sure opt in has info on these new
features to track there use and success").

  the room scan correction    scan_correct:<word> (telemetry.SCAN_CORRECT_EVENTS): the panel's words, once per check
                              opened (views/scan_correct.js TELL, run for real in tests/js/scan_correct.mjs and
                              scan_lineup.mjs); the server's on each correction made and each Undo (scan_correct.report_words)
  graphics switched off       house3d_gfx_off:<word> (HOUSE3D_EVENTS), sent by views/lights_map.js (tests/js/live_aboard_card.mjs)
  carry-along's new rule      plan_carry:held_back_receivers, the server's, once a move that held a receiver back
  a scan's guessed boxes      scan_guess:<word> (SCAN_GUESS_EVENTS), counted when the scan is saved

Held here: each list closed (a word not on it is dropped), each event counted where it happens and nowhere else, the
Install Base and the nightly summary naming every word, and nothing identifying able to ride in any of them: no room, no
plan, no size in metres, no id. A made-up house only: no real house data.

The count of carry-along's new rule is the engine's, and its two cases are in tests/engine/test_plan_carry_engine.py.

The count of a scan's guessed boxes when the scan is saved is the engine's (the command maps_scan_create), and its
case is in tests/engine/test_ws_maps_scan_create_part2.py.

The words of a correction and the counts of a correction made and undone are the engine's (scan_correct.py in the
engine package), and their cases are in tests/engine/test_scan_correct_report.py. The cases here read the engine's
scan_correct.py for its words and its refusal codes, and hold them to the report's lists.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from custom_components.padspan_ha.engine.padspan_engine import scan_correct as S
from custom_components.padspan_ha import telemetry as T
from custom_components.padspan_ha import ws_house3d_import as HI
from custom_components.padspan_ha.const import DATA_SETTINGS, DOMAIN
from tests.test_house3d_edit import disk  # noqa: F401  (the on-disk store fixture)
from tests.test_plan_build import _call

_ROOT = Path(__file__).resolve().parents[1]
_WWW = _ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha"
_NODE = shutil.which("node")
_NEW = T.SCAN_CORRECT_EVENTS | T.SCAN_GUESS_EVENTS | {f"house3d_gfx_off:{w}" for w in T.HOUSE3D_GFX_OFF} | {"plan_carry:held_back_receivers"}


def _counters(h) -> dict:
    return dict(h.data[DOMAIN].get(T._DATA_COUNTERS) or {})  # noqa: SLF001


def _ours(h, prefix: str) -> dict:
    return {k[len(prefix):]: v for k, v in _counters(h).items() if k.startswith(prefix)}


def _summary():
    path = _ROOT / "server" / "telemetry_summary.py"
    if not path.is_file():
        pytest.skip("no server/ in this tree (the Bright derivation carries none)")
    spec = importlib.util.spec_from_file_location("telemetry_summary", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ═══ the lists ════════════════════════════════════════════════════════════════

def test_each_list_is_closed_and_a_word_off_it_is_dropped():
    h = MagicMock()
    h.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data={"telemetry_enabled": True})}}
    for name in sorted(_NEW):
        assert T.event_allowed(name) and T.bump(h, name), name
    for bad in ("scan_correct:", "scan_correct:Kitchen", "scan_correct:applied_fit\n", "scan_correct:size_12", "scan_correct:refused_some_code",
                "scan_correct:applied_fit:Kitchen", "scan_guess:wardrobe", "scan_guess:bed:2", "house3d_gfx_off:Upstairs wall",
                "plan_carry:held_back_AA:BB:CC:DD:EE:FF"):
        assert not T.event_allowed(bad) and not T.bump(h, bad), bad
    assert set(_counters(h)) == _NEW
    assert T.SCAN_CORRECT_EVENTS == {f"scan_correct:{w}" for w in T.SCAN_CORRECT_JS + T.SCAN_CORRECT_SERVER}
    assert len(T.SCAN_CORRECT_WORDS) == len(set(T.SCAN_CORRECT_WORDS)), "no word twice"
    assert {f"house3d_gfx_off:{w}" for w in T.HOUSE3D_GFX_OFF} <= T.HOUSE3D_EVENTS and "held_back_receivers" in T.PLAN_CARRY_WORDS


def test_nothing_identifying_can_ride_in_the_new_words():
    """Every new word is a fixed lower-case word on its list: no room, no plan, no size in metres, no id. The report the
    words make passes the gate a send passes, and a house's own names never reach it."""
    for name in _NEW:
        assert re.fullmatch(r"[a-z0-9_]+:[a-z0-9_]+", name) and len(name) <= 64, name
        for rx in (T._MAC_RE, T._UUID_RE, T._HEX32_RE, T._KEY_RE, T._IPV4_RE, T._IPV6_RE, T._EMAIL_RE, T._ENTITY_RE):  # noqa: SLF001
            assert not rx.search(name), (name, rx.pattern)
    # Bands, never a number of metres: the server's words carry no digits but a band's edges.
    for w in T.SCAN_CORRECT_SERVER:
        assert not re.search(r"\d", w) or re.fullmatch(r"(rooms|size|stretch|match|miss)_(lt\d+|\d+_\d+|gt\d+|\d|3up)", w), w
    T.assert_shareable({"schema": 1, "install_id": "8f0d0f7e-2c8f-4c8a-9d1c-0f2c3d4e5f60", "usage": {n: 2 for n in _NEW}})


def test_the_server_receiver_needs_nothing_new():
    """telemetry.php checks the report's top-level keys and identifier shapes, never a usage key's name; stats.php sums
    every usage key it is given. So the new words need no server deploy."""
    php = _ROOT / "server" / "telemetry.php"
    if not php.is_file():
        pytest.skip("no server/ in this tree (the Bright derivation carries none)")
    src = php.read_text(encoding="utf-8")
    flat = json.dumps({"usage": {n: 3 for n in _NEW}})
    for p in re.findall(r"'(/.+?/i?)',", src[src.index("$shapes = array("):]):
        body, flags = p[1:p.rindex("/")], p[p.rindex("/") + 1:]
        assert not re.search(body.replace("\\'", "'"), flat, re.I if "i" in flags else 0), p
    assert "'usage'" in src and "scan_correct" not in src, "no list of usage names to extend"
    stats = (_ROOT / "server" / "stats.php").read_text(encoding="utf-8")
    assert "foreach (as_map(isset($r['usage']) ? $r['usage'] : null) as $ev => $n)" in stats


def test_every_refusal_the_server_can_answer_has_its_word():
    """A refusal is counted by its code, so a code the server answers with and the list lacks would be dropped unseen.
    Undo's own (nothing, moved_since) are the server's undo words; a warning's are warning_*."""
    src = (_ROOT / "custom_components" / "padspan_ha" / "engine" / "padspan_engine" / "scan_correct.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'Refused\("([a-z_]+)"', src))
    assert codes - {"nothing", "moved_since"} == set(T.SCAN_CORRECT_REFUSALS) | set(T.SCAN_CORRECT_WARNINGS), sorted(codes ^ set(T.SCAN_CORRECT_REFUSALS))


def test_the_install_base_names_every_new_word():
    ib = (_WWW / "views" / "installbase.js").read_text(encoding="utf-8")

    def block(head: str) -> str:
        i = ib.index(head)
        return ib[i:ib.index("      if (a === ", i + len(head))]
    sc, guess, gfx, carry = (block('if (a === "scan_correct")'), block('if (a === "scan_guess")'), block('if (a === "house3d_gfx_off")'),
                             block('if (a === "plan_carry")'))
    assert all(f"{w}:" in sc for w in T.SCAN_CORRECT_WORDS), [w for w in T.SCAN_CORRECT_WORDS if f"{w}:" not in sc]
    assert all(f"{k}:" in guess for k in T.SCAN_GUESS_KINDS) and '"scan"' in guess
    assert all(f"{w}:" in gfx for w in T.HOUSE3D_GFX_OFF) and "held_back_receivers:" in carry


def test_the_nightly_summary_shows_them():
    mod = _summary()
    assert set(mod._SCAN_CORRECT_JS) == {f"scan_correct:{w}" for w in T.SCAN_CORRECT_JS}  # noqa: SLF001
    assert set(mod._SCAN_CORRECT_SERVER) == {f"scan_correct:{w}" for w in T.SCAN_CORRECT_SERVER}  # noqa: SLF001
    assert set(mod._SCAN_GUESS) == T.SCAN_GUESS_EVENTS and set(mod._GFX_OFF) == {f"house3d_gfx_off:{w}" for w in T.HOUSE3D_GFX_OFF}  # noqa: SLF001
    assert "plan_carry:held_back_receivers" in mod._PLAN_UPLOAD  # noqa: SLF001
    reports = [{"install_id": "a", "usage": {"scan_correct:previewed": 3, "scan_correct:applied_fit": 3, "scan_correct:size_15_30": 2,
                                             "scan_correct:undone_within_day": 1, "scan_guess:scan": 1, "scan_guess:bed": 2,
                                             "house3d_gfx_off:shown": 1}},
               {"install_id": "b", "usage": {"scan_correct:applied_points": 1, "scan_correct:miss_lt10": 1, "scan_correct:previewed": 1}}]
    out = "\n".join(mod.scan_correct_section(reports))
    assert re.search(r"previewed\s+4\s+2 installs", out) and re.search(r"applied_points\s+1\s+1 installs", out) and re.search(r"bed\s+2\s+1 installs", out)
    assert "Corrections that didn't hold: 1 of 4 undone within a day (25%)" in out
    assert "back_tap" not in out and "none reported" not in out.split("graphics switched off")[0], "words not seen left out"
    assert "scan_correct_section(reports)" in (_ROOT / "server" / "telemetry_summary.py").read_text(encoding="utf-8")


# ═══ the panel's words: the same lists, and the harnesses ═══════════════════════

@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_the_panels_words_are_the_reports():
    """views/scan_correct.js counts from its lists, the server drops what is not on its own: the same words, or a count
    vanishes. The harness also holds each word to where it is said (tests/js/scan_correct.mjs "Report: ...")."""
    res = subprocess.run([_NODE, str(_ROOT / "tests" / "js" / "scan_correct.mjs"), str(_WWW)], capture_output=True, text=True, timeout=180)
    lines = [ln for ln in res.stdout.splitlines() if ln.startswith("{")]
    assert lines, f"the harness itself failed:\n{res.stderr[-3000:]}"
    out = json.loads(lines[-1])
    assert not out["failures"], json.dumps(out["failures"], indent=1)
    assert tuple(out["lists"]["tell"]) == T.SCAN_CORRECT_JS
    assert tuple(out["lists"]["warnings"]) == T.SCAN_CORRECT_WARNINGS and tuple(out["lists"]["refusals"]) == T.SCAN_CORRECT_REFUSALS
    reported = [k for k in out["cases"] if k.startswith("Report: ")]
    assert len(reported) >= 14 and all(out["cases"][k] for k in reported), reported


def test_the_graphics_off_words_are_sent_from_one_place_once_a_page():
    """lights_map.js sends house3d_gfx_off:<word> through one helper, each word once per page load (as house3d_fallback);
    tests/js/live_aboard_card.mjs runs it ("graphics off: ...")."""
    js = (_WWW / "views" / "lights_map.js").read_text(encoding="utf-8")
    assert js.count("telemetry(`house3d_gfx_off:${w}`)") == 1 and "_laGfxSent.has(w)" in js
    said = {w for ln in js.splitlines() if "_laGfxCount(" in ln for w in re.findall(r'"([a-z_]+)"', ln)} - {"no_webgl"}   # the reason it reads
    assert said == set(T.HOUSE3D_GFX_OFF), said
    house = (_WWW / "views" / "live_aboard_house.js").read_text(encoding="utf-8")
    assert 'export const GFX_OFF_WORDS = ["shown", "back_auto", "back_tap"];' in house and "GFX_OFF_WORDS.map(w => `house3d_gfx_off:${w}`)" in house
    card = (_ROOT / "tests" / "js" / "live_aboard_card.mjs").read_text(encoding="utf-8")
    assert all(f'"house3d_gfx_off:{w}"' in card for w in T.HOUSE3D_GFX_OFF)


# ═══ the room scan correction: the server's words ═══════════════════════════════

def _fit(kx: float, ky: float, match: float | None = 0.97, via: str | None = None) -> dict:
    return {"factor": [kx, ky], "match": match, **({"hand": {"via": via}} if via else {})}


@pytest.mark.parametrize("p,hand,accepted", [
    ({"fit": _fit(0.85, 0.8)}, None, False), ({"fit": _fit(3.9, 0.26, 0.1), "warning": {"code": "not_this_room"}}, None, True),
    ({"fit": _fit(1.0, 1.0, None, "points"), "misses": [9.0, 0.0], "hand_in": {"pairs": [((0, 0), (0, 0), True)] * 2}}, {"with": "x"}, False),
    ({"mode": "place", "misses": [0.0, 99.0], "pairs": [((0, 0), (0, 0), "check")] * 2}, True, False),
])
def test_whatever_a_correction_did_its_words_are_on_the_list(p, hand, accepted):
    assert all(f"scan_correct:{w}" in T.SCAN_CORRECT_EVENTS for w in S.report_words(p, hand, accepted))


# ═══ a scan's furniture guessed as boxes ═══════════════════════════════════════

def test_guessed_boxes_are_counted_by_kind_and_measured_pieces_not():
    guessed = lambda kind: {"recipe": {"kind": kind}, "height_guessed": True}  # noqa: E731
    got = HI.scan_guess_counts([guessed("bed"), guessed("dresser"), guessed("box"), guessed("chair"), guessed("chair"), guessed("sofa"),
                                guessed("table"), {"recipe": {"kind": "bed"}}])
    assert got == {"bed": 1, "storage": 1, "other": 1, "chair": 2, "sofa": 1, "table": 1}, "a measured bed (no guess) is not counted"
    assert set(got) <= set(T.SCAN_GUESS_KINDS) and HI.scan_guess_counts([{"recipe": {"kind": "bed"}}]) == {} and HI.scan_guess_counts(None) == {}
