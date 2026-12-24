# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Health's "Problems found" in words a house owner understands (2026-11-21).

The checks read like an engineer's log: "LOO mean error: 1.85 m", "Average
RSSI variance 31.0 dBm²", "Scanner disagrees with consensus", "bidirectional
transitions", the "fabric" in every map critic. And a brand-new house, with
nobody calibrated yet, was told it had a CRITICAL "No calibration data" while
its rooms already came from the nearest receiver.

Every check is still there. What changed is the words and one severity rule:
the title says what the person would notice, the message why, the action
what to do; the measurements and terms moved to `detail`, kept, not removed.
What a house still being set up simply hasn't done yet is its next step
("info"), never a critical problem. And each problem that has a screen where
it is fixed names it (`go`), for Health's "Go there" button.

The cases of the command `system_critics`, which runs in the engine, are in tests/engine/test_ws_diagnostics.py. This
file keeps the run of Health in node and the cases of the Overview and of the voice sentences.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


# ── Health, run (tests/js/plain_problems.mjs) ────────────────────────────────

@pytest.fixture(scope="module")
def shown() -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    r = subprocess.run([node, str(ROOT / "tests" / "js" / "plain_problems.mjs"), str(ROOT).replace("\\", "/")],
                       capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_health_shows_each_problem_plainly_with_its_go_there(shown) -> None:
    bad = {k: v for k, v in shown.items() if not v["ok"]}
    assert not bad, json.dumps(bad, indent=2, ensure_ascii=False)[:3000]
    assert len(shown) >= 24


# ── "No rooms yet": one next step on the Overview ────────────────────────────

def test_the_overview_names_one_place_to_draw_rooms() -> None:
    """It named three places for the same fix (Mapping → Layout in the 3D
    house, Mapping → Edit under the room list, Mapping → Layout again in the
    "not built yet" banner) and Basic a fourth. Now every one says Setup's
    Draw the rooms step, the step Setup and Getting started name, each in a
    whole sentence of its own through t() (the Overview is translated), and
    where this build has Setup, a button opens that step. The "not built yet"
    banner said the layout then built itself from the drawn rooms; it never
    does (wizard_build.js: only on a press), so it names Put it on the map on
    Setup's Finish step, and Commit this layout."""
    src = (ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha" / "views" / "overview.js").read_text(encoding="utf-8")
    for said in ('t("No rooms yet. Draw them in Setup\'s Draw the rooms step.")',
                 't("No rooms drawn yet. Draw them in Setup\'s Draw the rooms step.")',
                 't("Your floor plans have rooms or receivers on them, but the room layout PadSpan works from is still empty. '
                 'It isn\'t built by itself: press Put it on the map on Setup\'s Finish step (in Advanced and Development modes, '
                 'Commit this layout in Mapping → Layout does it too). There is nothing separate to migrate.")'):
        assert src.count(said) == 1, said
    for gone in ("Go to Mapping → Edit to draw room boundaries", "Go to Mapping \\u2192 Layout and place scanners",
                 '"Setup\'s Draw the rooms step" : "Mapping → Layout"'):
        assert gone not in src, gone
    btn = src[src.index("function _drawRoomsBtn(ctx) {"):][:400]
    assert 'ctx.actions.openSetupStep("rooms")' in btn and '_ovSurfaces(["setup"], ctx.state.settings)' in btn
    assert 't("Draw the rooms")' in btn
    assert src.count("_drawRoomsBtn(ctx)") == 3, "the room list and the banner have the button (and its definition)"
    for lang in ("de", "fr", "nl"):
        # The Overview's words are its group's, screens (scripts/i18n_coverage.py GROUPS).
        data = json.loads((ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha" / "i18n" / lang / "screens.json").read_text(encoding="utf-8"))
        step = data["Draw the rooms"]
        assert step in data["No rooms yet. Draw them in Setup's Draw the rooms step."], (lang, "names the step as Setup shows it")


# ── Voice: the sentences Assist needs, in the panel ──────────────────────────

def test_the_voice_sentences_in_the_panel_are_the_documented_ones() -> None:
    """"Which room is Alice in?" needs sentences in config/custom_sentences that
    only docs/GETTING_STARTED.md gave. Settings → Tracking → Home Assistant and
    integrations shows them word for word, for the intent intents.py registers
    and the slot it reads."""
    from custom_components.padspan_ha import intents

    src = (ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha" / "views" / "settings.js").read_text(encoding="utf-8")
    block = src[src.index("export const VOICE_SENTENCES_YAML = ["):]
    block = block[:block.index("].join(")]
    # Each line is a JS string literal, in single quotes when it holds double ones.
    lines = [a or b for a, b in re.findall(r"'([^']*)'|\"([^\"]*)\"", block)]
    docs = (ROOT / "docs" / "GETTING_STARTED.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    fence = docs[docs.index("```yaml\nlanguage: \"en\"\nintents:\n  PadSpanWhereIs:"):]
    fence = fence[len("```yaml\n"):fence.index("\n```", 8)]
    assert lines == fence.split("\n"), (lines, fence)
    assert f"  {intents.INTENT_WHERE_IS}:" in lines and "{padspan_person}" in fence
    assert 'export const VOICE_SENTENCES_PATH = "config/custom_sentences/en/padspan.yaml";' in src
    assert "config/custom_sentences/en/padspan.yaml" in docs
    card = src[src.index("function _voiceQuestionsCard(ctx, el) {"):]
    card = card[:card.index("\n}\n")]
    assert "copyText(VOICE_SENTENCES_YAML)" in card
    # Whole sentences, each with the name in it, as the intent answers them (intents.where_is_answer).
    for s in ("`Which room is ${who} in?`", "`${who} is in the Kitchen.`", "`${who} is probably in the Kitchen.`", "`${who} is away.`"):
        assert s in card, s
    assert intents.where_is_answer({"a": {"user_label": "Alice", "room": "Kitchen", "room_confidence": 0.9, "age_s": 1}},
                                   "Alice", 600) == "Alice is in the Kitchen."
