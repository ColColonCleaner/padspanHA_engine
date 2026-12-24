# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The start of December 1, 2026 (00:00 Pacific): one moment, everywhere.

From 2026-12-01T08:00:00Z (the owner, 2026-11-25):

  * the free basics are on (licence.free_basics): exact placement, the plain
    wall screen and the 3D house's basics at any tier (what moves and what
    stays Pro: tests/test_free_basics.py), and Live Aboard comes on once
    where it was never a choice;
  * Advanced map creation (maps) and the new Robot vacuum add-on (vacuum)
    go on sale (licence.ADDON_ON_SALE_FROM; editions.js on_sale_from), so
    every robot-vacuum feature, free until then, needs PadSpan Pro, the
    Robot vacuum add-on or a Bright key (vacuum_import.licensed; the panel's
    editions.js vacuumAllowed);
  * the licence card offers both, at the Black Friday half price until the
    sale ends, and at 30% off to an install that holds the other of the two,
    whichever is lower, never both (editions.js addonPriceFor, addonBuyUrl);
  * an administrator without Pro sees "The 3D house is now free" once
    (panel.js _freeHouseCard; its own flag, house3d_free_card_done).

Each switches by itself on a running install: the backend reads the clock on
every call (licence._clock; the suite's day is before the moment,
tests/conftest.py), the panel follows the backend's word with its next
settings read (settings.free_basics, settings.addons_on_sale), and the
commercial words (prices, offers) go by the panel's own clock at the same
moment. Each part is held here just before and at the moment. The site's
switch at the same moment is tests/test_site_claims.py.
"""

from __future__ import annotations

from padspan_engine import licence
from padspan_engine.const import DATA_SETTINGS, DOMAIN, FREE_BASICS_FROM_TS
_T = float(FREE_BASICS_FROM_TS)
_JUST_BEFORE = _T - 1


def _at(monkeypatch, ts: float) -> None:
    monkeypatch.setattr(licence, "_clock", lambda: ts)


def test_the_rungs_and_the_add_ons_on_sale_switch_at_the_moment(monkeypatch) -> None:
    assert licence.free_basics(_JUST_BEFORE) is False and licence.free_basics(_T) is True
    for a in licence.ADDONS:
        # OS 2 Local for Control4 (licence.NOT_ON_SALE) is not on sale at either moment: it has none yet.
        assert licence.addon_on_sale(a, _JUST_BEFORE) is (a not in ("maps", "vacuum", *licence.NOT_ON_SALE)), a
        assert licence.addon_on_sale(a, _T) is (a not in licence.NOT_ON_SALE), a
    _at(monkeypatch, _JUST_BEFORE)
    assert (licence.placement_tier(), licence.house3d_tier()) == ("bright", "pro")
    assert "maps" not in licence.addons_on_sale() and "vacuum" not in licence.addons_on_sale()
    _at(monkeypatch, _T)
    assert (licence.placement_tier(), licence.house3d_tier()) == ("free", "free")
    assert licence.addons_on_sale() == [a for a in licence.ADDONS if a not in licence.NOT_ON_SALE]
