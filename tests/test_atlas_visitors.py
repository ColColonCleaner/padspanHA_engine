# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The Atlas's visitors list (the owner, 2026-12-13: "It's a visitor, maybe list visitors on atlas in the lower
left corner"): padspan_ha/guests_here, the visitors in the house now and their rooms, from Guests' stays
(guest_tags.py). Guests off: nobody, and the store is not made. With Enhanced security on, names go only to an
administrator, as guests_get's do, and anyone else gets nobody, never a refusal.

The engine holds the read's body, so tests/engine/test_ws_guests.py holds the read's four cases. This file keeps the
cases of the Atlas's card."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_WWW = _ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha"
_NODE = shutil.which("node")


def _src(rel: str) -> str:
    return (_WWW / rel).read_text(encoding="utf-8")


# ── the card on the Atlas (views/atlas_visitors.js), run ─────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def run() -> dict:
    if _NODE is None:
        pytest.skip("node is not installed")
    res = subprocess.run([_NODE, str(Path(__file__).parent / "js" / "atlas_visitors.mjs"), str(_WWW)],
                         capture_output=True, text=True, encoding="utf-8", timeout=180)
    lines = [ln for ln in res.stdout.strip().splitlines() if ln.startswith("{")]
    assert lines, f"the harness itself failed:\n{res.stderr[-3000:]}"
    return json.loads(lines[-1])


@pytest.mark.parametrize("prefix,least", [("off:", 1), ("list:", 4), ("empty:", 3), ("poll:", 4), ("fails:", 1), ("again:", 1),
                                          ("place:", 4), ("german:", 1)])
def test_the_card(run: dict, prefix: str, least: int) -> None:
    got = {k: v for k, v in run["cases"].items() if k.startswith(prefix)}
    assert len(got) >= least, f"{prefix} ran {len(got)} of {least}: {sorted(run['cases'])}"
    bad = [f for f in run["failures"] if f["name"].startswith(prefix)]
    assert all(got.values()) and not bad, json.dumps(bad[:3], indent=2, ensure_ascii=False)[:4000]


def test_the_atlas_hands_it_only_with_guests_on_and_reads_only_guests_here() -> None:
    lp = _src("lights_panel.js")
    assert "if (s.guest_tags_enabled !== undefined) this.state._guestsOn = s.guest_tags_enabled === true;" in lp
    assert "if(VISITORS && this.state._guestsOn === true){" in lp and "if(this._vcard) this._vcard.stop();" in lp
    assert 'read: ()=>this._ws({ type:"padspan_ha/guests_here" })' in lp and "visitorsCard: this._visitorsCardNow()," in lp
    # Not tied to Show people: nothing about people on the way in (the owner's house has it off).
    i = lp.index("  _visitorsCardNow(){")
    assert "people" not in lp[i:lp.index("\n  }\n", i)].lower()
    card = _src("views/atlas_visitors.js")
    assert "callWS" not in card and "type:" not in card and "o.read()" in card, "the card asks only through its host"


def test_the_map_mounts_it_at_the_lower_left_where_the_robot_card_sits() -> None:
    lm = _src("views/lights_map.js")
    assert ("const vc = host.visitorsCard ? host.visitorsCard.node({ on: DISPLAY, wall: !!host.wall, "
            "foot: () => cornerFoot(false), pin: robotPin,\n      left: railClear }) : null;") in lm
    # Past the map's rail (☰ ★ ⚙ …), which lies over that corner's left edge (the owner's wall, 2026-12-13 twin shot).
    assert 'mapCard.querySelector(".lv-rail")' in lm and "return column && a.right > b.left ? Math.round(a.right - b.left) : 0;" in lm
    # Only a rail that is a column reaching the card's foot (on a phone it is a row across the top: review 2026-12-13).
    assert "const column = a.width > 0 && a.height > a.width && a.bottom >= b.bottom - 80;" in lm
    # Both corners follow ⛶ pinning, whichever card is there; the list's reads stop with the page.
    assert "const f = robotEl || visitorsEl ? robotFull() : null;" in lm and "w.mount = cornersMount;" in lm
    assert "if(this._vcard) this._vcard.stop();" in _src("lights_panel.js").split("disconnectedCallback(){", 1)[1]
    assert "const cornersMount = () => { robotMount(); visitorsMount(); };" in lm and "la3dPaints.push(cornersMount);" in lm
    assert lm.count("cornersMount();") == 2          # as the map card is built, and on a kept card's refresh
    # The left corner keeps clear of a wall's scene row and Live Aboard's bar, not of ⛶ (at the right).
    assert "return Math.max(right && robotFull() ? 44 : 0, row);" in lm
    assert 'c.card.style.setProperty("--lv-pin-l",' in _src("views/atlas_screen.js")
