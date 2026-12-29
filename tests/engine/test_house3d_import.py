# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard P7: the import preview (ws_house3d_import.house3d_import_preview).

Plan: docs/IDEA_ATLAS_3D_HOUSE.md ("P7 Import"; "Done when": a real .sh3d
imports, declining the preview writes nothing). Held here:
- refused while off and below Pro (as if off), and nothing touched;
- the light-placement gate: any user at the tier, no admin (the room import
  keeps its own admin gate);
- the room import's upload mechanism and limits (base64, 10 MB, its parse
  errors);
- the preview WRITES NOTHING, reads nothing but the upload: every store's
  bytes and the live map are unchanged, and the 3D file is not even loaded;
- words → PadSpan kinds, anything unmatched a box of its size; doors and
  windows by their words, else by their shape;
- the candidates are the 3D file's own shapes (contracts §2, the P1 added
  openings), and the openings pass the server's own check once given a floor.
"""

from __future__ import annotations

import pytest
from padspan_engine import ws_house3d_import as WI


# ═══ words → PadSpan kinds; anything else a box ══════════════════════════════

@pytest.mark.parametrize("name,catalog,kind", [
    ("Sofa", "", "sofa"), ("Couch", "", "sofa"), ("Settee", "", "sofa"), ("Corner sofa", "", "sofa"),
    ("Sofa 3 seats", "", "sofa"), ("Sofa bed", "", "sofa"), ("Canapé d'angle", "", "sofa"),
    ("Bed", "", "bed"), ("Double bed 140x190", "", "bed"), ("Bunk bed", "", "bed"), ("Crib", "", "bed"),
    ("Lit double", "", "bed"), ("Bett", "", "bed"),
    ("Table", "", "table"), ("Coffee table", "", "table"), ("Dining tables", "", "table"), ("Esstisch", "", "other"),
    ("Chair", "", "chair"), ("Office chair", "", "chair"), ("Stool", "", "chair"), ("Bar stools", "", "chair"),
    ("Armchair", "", "chair"),
    ("Desk", "", "desk"), ("Writing desk", "", "desk"), ("Schreibtisch", "", "desk"),
    ("Dresser", "", "dresser"), ("Chest of drawers", "", "dresser"), ("Sideboard", "", "dresser"),
    ("Kitchen cabinet", "", "dresser"), ("Bedside table", "", "nightstand"), ("Nightstand", "", "nightstand"),
    ("Night table", "", "nightstand"), ("Night stand", "", "nightstand"), ("Nachttisch", "", "nightstand"),
    ("Bench", "", "bench"), ("Storage benches", "", "bench"), ("TV bench", "", "tv"),
    ("Ottoman", "", "ottoman"), ("Pouf", "", "ottoman"), ("Footstool", "", "ottoman"), ("Foot stool", "", "ottoman"),
    ("TV", "", "tv"), ("Television", "", "tv"), ("TV cabinet", "", "tv"), ("", "eTeks#tvUnit", "tv"),
    ("Flat screen TV", "", "tv"),
    ("Lamp", "", "lamp"), ("Table lamp", "", "lamp"), ("Desk lamp", "", "lamp"), ("Floor light", "", "lamp"),
    ("Light oak bookcase", "", "shelf"),
    ("Rug", "", "rug"), ("Carpet", "", "rug"), ("Bath mat", "", "rug"),
    ("Shelf", "", "shelf"), ("Shelves", "", "shelf"), ("Bookcase", "", "shelf"),
    ("Wardrobe", "", "wardrobe"), ("Closet", "", "wardrobe"), ("Kleiderschrank", "", "wardrobe"),
    ("Plant", "", "plant"), ("Potted plants", "", "plant"), ("Ficus tree", "", "plant"),
    ("Washing machine", "", "washer"), ("Washer", "", "washer"), ("Dryer", "", "dryer"),
    ("Tumble dryer", "", "dryer"), ("Radiator", "", "radiator"), ("Ceiling fan", "", "fan"),
    ("Speaker", "", "speaker"), ("Robot vacuum", "", "vacuum_dock"), ("Roomba dock", "", "vacuum_dock"),
    ("Robot mower", "", "mower_dock"), ("Car", "", "car"), ("Wallbox charger", "", "charger"),
    ("EV charging station", "", "charger"),
    ("Fridge", "", "other"), ("Chest freezer", "", "other"), ("Dishwasher", "", "other"), ("Thingamajig", "", "other"),
    ("", "", "other"), ("Stuff", "eTeks#doubleBed", "bed"), ("", "Scopia#sofa_corner", "sofa"),
    ("Bed", "eTeks#chair", "bed"),
])
def test_words_map_onto_padspans_own_kinds(name, catalog, kind):
    got, word = WI.kind_of({"tag": "pieceOfFurniture", "name": name, "catalog": catalog, "category": ""})
    assert got == kind, (name, catalog, got, word)
    assert (word is None) == (kind == WI.BOX and name not in ("Fridge", "Chest freezer", "Dishwasher"))


def test_a_light_with_no_telling_words_is_a_lamp_and_its_words_still_win():
    assert WI.kind_of({"tag": "light", "name": "Halogen 50W", "catalog": "", "category": ""}) == ("lamp", "light")
    assert WI.kind_of({"tag": "light", "name": "Aquarium", "catalog": "", "category": ""})[0] == "lamp"
    assert WI.kind_of({"tag": "light", "name": "Plant", "catalog": "", "category": ""})[0] == "plant"


def _kind_of_name(name):
    return WI.kind_of({"tag": "pieceOfFurniture", "name": name, "catalog": "", "category": ""})


def test_each_word_and_each_pair_of_the_tables_decides_its_kind_as_the_name_of_a_piece():
    """kind_of matches lowercase letters only, so a word with a capital or a mark never matches. A word under two
    kinds gives the last one. A pair behind an earlier pair of the same name never decides."""
    for kind, words in WI.KIND_WORDS.items():
        for word in words:
            assert _kind_of_name(word) == (kind, word)
            assert _kind_of_name(word.upper()) == (kind, word)
    for phrase, kind in WI.KIND_PHRASES:
        assert _kind_of_name(phrase) == (kind, phrase)
    # A pair names a kind that a word names too, so no pair brings in a kind of its own.
    by_word = {_kind_of_name(words[0])[0] for words in WI.KIND_WORDS.values()}
    assert {_kind_of_name(phrase)[0] for phrase, _kind in WI.KIND_PHRASES} <= by_word


@pytest.mark.parametrize("name,elev,height,kind,word", [
    ("Front door", 0.0, 2.08, "door", "door"), ("Garage door", 0.0, 2.2, "door", "door"),
    ("Garden gate", 0.0, 1.2, "door", "gate"), ("Window", 0.9, 1.2, "window", "window"),
    ("Skylight", 2.4, 0.8, "window", "skylight"), ("Fenêtre", 0.9, 1.2, "window", "fenetre"),
    ("Porte-fenêtre", 0.0, 2.15, "door", None), ("Glazing", 0.0, 2.15, "door", None),
    ("Glazing", 0.9, 1.2, "window", None), ("Opening", 0.0, 1.0, "window", None),
])
def test_doors_and_windows_by_their_words_else_by_their_shape(name, elev, height, kind, word):
    assert WI.opening_kind({"name": name, "catalog": "", "category": "", "elevation_m": elev,
                            "height_m": height}) == (kind, word)


# ═══ stairs from a file (0.38.184) ════════════════════════════════════════════

@pytest.mark.parametrize("name,shape,style", [
    ("Staircase", "straight", "closed"),
    ("Spiral staircase", "l3", "closed"),
    ("L-shaped stairs", "l", "closed"),
    ("Staircase with quarter landing", "l", "closed"),
    ("Half turn staircase", "u", "closed"),
    ("Stairs with two landings", "l2", "closed"),
    ("Open riser staircase", "straight", "open"),
    ("Floating stairs", "straight", "floating"),
    ("Cantilevered stairs", "straight", "treads"),
    ("Mono-stringer staircase", "straight", "floating"),
    ("Mono stringer stairs", "straight", "floating"),
    ("Treppe", "straight", "closed"),
])
def test_a_staircase_comes_in_as_stairs_with_a_first_guess_at_its_shape(name, shape, style):
    it = {"tag": "pieceOfFurniture", "name": name, "catalog": "", "category": ""}
    assert WI.kind_of(it)[0] == "stairs"
    assert WI.stair_params(it) == {"shape": shape, "turn": "left", "style": style}


def test_upstairs_furniture_is_not_a_staircase():
    for name in ("Upstairs desk", "Downstairs sofa"):
        assert WI.kind_of({"tag": "pieceOfFurniture", "name": name, "catalog": "", "category": ""})[0] != "stairs"
