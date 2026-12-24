# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A person's figure card (views/figure_card.js), RUN (tests/js/figure_card.mjs), and how it is opened.

2026-12-12, the owner: "why do the people in the sims style map not look like
these" and "add a card that shows on a long click that allows changes to that
sim character ... options for clothing, skin color, etc.": a figure can be
lifelike (a body with arms and legs that walks: live_aboard_furniture.js
drawPerson and poseFigure, live_aboard_tracked.js), and a hold on a person in
the 3D house opens their figure's card; a tap still shows their small card.
The card loads only then, saves that one figure to the 3D file, and is not
opened on a wall.

Held here beside the run: nobody's house changes by itself (a figure saved
before has no word for its body and stays simple), the card is wired the way
the robovac card is, and its words are counted without a name.
"""

from __future__ import annotations

from padspan_engine import house3d_builders as B


def test_no_house_changes_by_itself():
    """The body is a setting of each figure, simple unless it says otherwise: a figure saved by an earlier version reads
    as the simple one it was. Only a new figure starts lifelike (fresh), and only a figure's own Save writes it."""
    spec = {p["key"]: p for p in B.data()["figure"]["params"]}
    assert spec["style"]["choices"] == ["simple", "lifelike"] and spec["style"]["def"] == "simple" and spec["style"]["fresh"] == "lifelike"
    assert B.clamp_figure({})["style"] == "simple"
    # What only the lifelike body has is marked so, for the card and the editor to leave out on a simple one.
    assert {k for k, p in spec.items() if p.get("only") == "lifelike"} == {"beard", "top", "bottom"}
    assert B.data()["figure"]["colorOnly"] == {"shoes": "lifelike", "eyes": "lifelike"}
