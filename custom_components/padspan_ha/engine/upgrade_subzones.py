# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the subzones and the figures of persons are upgraded (docs/07_UPGRADE.md, 7.5.3 and 7.7)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .upgrade_house import read_outline
from .upgrade_readers import as_dict, as_number, dict_of
from .upgrade_run import Run

SUBZONES, FIGURES = "padspan_ha.subzones", "padspan_ha.house3d"
MOST_CORNERS = 64
COLOR = re.compile(r"#[0-9a-f]{6}")
# Each choice for a figure, by its old key: the column, and the new word for each old one. The first word is the default.
CHOICES = {
    "style": ("figure_style", {"simple": "simple", "lifelike": "lifelike"}),
    "build": ("body_build", {"medium": "medium", "slim": "slim", "broad": "broad"}),
    "hair": ("hair_style", {word: word for word in ("short", "none", "long", "bun", "ponytail", "curly")}),
    "top": (
        "upper_clothes_type",
        {"long": "long_sleeves", "tee": "short_sleeves", "hoodie": "hoodie", "jacket": "jacket"},
    ),
    "bottom": ("lower_clothes_type", {"trousers": "trousers", "shorts": "shorts", "skirt": "skirt"}),
}
# Each color of a figure, by its old key: the column and the old default.
COLORS = {
    "hair": ("hair_color", "#3a2a1a"),
    "skin": ("skin_color", "#c8956d"),
    "eyes": ("eye_color", "#5b3a26"),
    "top": ("upper_clothes_color", "#224466"),
    "bottom": ("lower_clothes_color", "#333333"),
    "shoes": ("shoe_color", "#2b2b2f"),
}


def create(run: Run) -> None:
    for key, stored in as_dict(run.stores.data("subzones"), "zones").items():
        _add_subzone(run, key, dict_of(stored))
    for entity_id, stored in as_dict(run.stores.data("house3d"), "figures").items():
        _add_figure(run, entity_id, dict_of(stored))


def _add_subzone(run: Run, key: str, stored: Mapping[str, Any]) -> None:
    name, floor, outline = (
        str(stored.get("name") or ""),
        run.house.floor_key(stored.get("floor_id")),
        read_outline(stored),
    )
    if not name or floor is None or outline is None or len(outline[1]) > MOST_CORNERS:
        run.notes.add(SUBZONES, "subzone", "subzone_not_readable", key, name=name)
        return
    shape, corners = outline
    sensor = str(stored.get("sensor") or "")
    piece = run.pieces.get(str(stored.get("piece_id")))
    subzone_id = run.subzones[key] = run.add(
        "subzone",
        floor_id=run.house.floors[floor],
        name=name,
        outline_shape=shape,
        enter_margin_m=_between(stored.get("enter_m"), 0.1, 3.0),
        leave_margin_m=_between(stored.get("leave_m"), 0.3, 3.0),
        dwell_s=_between(stored.get("dwell_s"), 5.0, 600.0),
        occupancy_sensor_id=run.entity(sensor) if sensor.startswith("binary_sensor.") else None,
        attached_to=piece.object_id if piece else None,
    )
    for position, (x, y) in enumerate(corners):
        run.add("subzone_corner", subzone_id=subzone_id, outline_shape=shape, outline_position=position, x_m=x, y_m=y)


def _between(stored: Any, usual: float, most: float) -> float:
    number = as_number(stored)
    return usual if number is None else min(max(number, 0.0), most)


def _add_figure(run: Run, entity_id: str, stored: Mapping[str, Any]) -> None:
    person_id = run.person(entity_id)
    if person_id is None:
        run.notes.add(FIGURES, "person_figure", "figure_of_no_person", entity_id)
        return
    settings = as_dict(stored, "params")
    height = as_number(settings.get("height_m"))
    values: dict[str, Any] = {}
    for key, (column, words) in CHOICES.items():
        word = settings.get(key, next(iter(words)))
        if word not in words:
            run.notes.add(FIGURES, "person_figure", "figure_choice_not_known", entity_id, old_value=word)
        values[column] = words.get(word, next(iter(words.values())))
    for key, (column, usual) in COLORS.items():
        color = str(as_dict(settings, "colors").get(key)).lower()
        values[column] = color if COLOR.fullmatch(color) else usual
    run.add(
        "person_figure",
        person_id=person_id,
        creation_method="photo" if stored.get("origin") == "photo" else "editor",
        height_m=min(max(1.75 if height is None else height, 1.0), 2.1),
        has_beard=int(settings.get("beard") is True),
        has_glasses=int(settings.get("glasses") is True),
        has_cap=int(settings.get("hat") is True),
        **values,
    )
