# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the furniture, the stairs and the imported furniture libraries are upgraded (docs/07_UPGRADE.md, 7.7).

A piece had a recipe: its type, its settings, its colors and its size. The look of a beacon or a scanner had one too. So this
module also creates an object from a recipe for the later part (`upgrade_objects.py`).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .upgrade_house import HOUSE3D
from .upgrade_readers import as_color, as_dict, as_list, as_number, as_size, as_word, as_z, dict_of, time_ms
from .upgrade_run import Run

CREATION_METHODS = {"photo": "photo", "library": "shared_library", "import": "import"}
MOST_COLORS = 6
RAILING_STYLES = {"balustrade": "balustrade", "topless": "no_top_rail", "single_bar": "single_bar"}
STAIRS_SETTINGS = ("shape", "turn", "style", "rail", "rail_style", "to_floor")
# A piece that a person kept from a room scan is this close to the place in the scan's file.
SAME_PLACE_M = 0.05


@dataclass(frozen=True, slots=True)
class Piece:
    """A piece of furniture that has its row, for the strips on it and for the marker of its entity."""

    object_id: int
    floor: str
    x_m: float
    y_m: float
    z_m: float
    rotation_degrees: float
    entity: str | None

    def place(self, x: float, y: float, z: float) -> tuple[float, float, float]:
        """The place on the floor for a place on the piece."""
        angle = math.radians(self.rotation_degrees)
        return (
            self.x_m + x * math.cos(angle) - y * math.sin(angle),
            self.y_m + x * math.sin(angle) + y * math.cos(angle),
            self.z_m + z,
        )


@dataclass(frozen=True, slots=True)
class Model:
    """A model of a furniture library, with its own size."""

    id: int
    size_m: tuple[float, float, float]


def create(run: Run) -> None:
    """Creates the furniture libraries and the pieces. Gives each suggestion of a room scan the piece that a person kept."""
    models = _add_libraries(run)
    kept: list[tuple[Piece, str]] = []
    for key, stored in as_dict(run.stores.data("house3d"), "pieces").items():
        piece = _add_piece(run, models, key, dict_of(stored))
        if piece is not None:
            run.pieces[key] = piece
            if dict_of(stored).get("origin") == "import":
                kept.append((piece, form_type_of(as_dict(stored, "recipe"))))
    _answer_suggestions(run, kept)


# -- the furniture libraries -----------------------------------------------------------------------------------------------


def _add_libraries(run: Run) -> dict[str, Model]:
    """Each imported library with its models. Gives the models by their key in a recipe, such as `kitchen/12`."""
    models: dict[str, Model] = {}
    for path in sorted(run.config_dir.glob("padspan_ha/models/*/catalog.json")):
        try:
            catalog = dict_of(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            catalog = {}
        if not isinstance(catalog.get("items"), list):
            run.notes.add(HOUSE3D, "furniture_library", "library_not_readable", path.parent.name)
            continue
        name = str(catalog.get("name") or path.parent.name)
        taken = run.db.execute("SELECT 1 FROM furniture_model_library WHERE library_name = ?", (name,)).fetchone()
        library_id = run.add("furniture_model_library", library_name=f"{name} ({path.parent.name})" if taken else name)
        rows: dict[str, Model] = {}
        for item in map(dict_of, catalog["items"]):
            model_id = str(item.get("id") or item.get("key"))
            width, depth, height = (as_size(item.get(part)) for part in ("width_m", "depth_m", "height_m"))
            if width is None or depth is None or height is None:
                run.notes.add(HOUSE3D, "furniture_model", "model_not_readable", str(item.get("key")), name=model_id)
                continue
            if model_id not in rows:
                row_id = run.add(
                    "furniture_model",
                    furniture_model_library_id=library_id,
                    library_model_id=model_id,
                    name=str(item.get("name") or model_id),
                    category=as_word(item.get("category")) or None,
                    manufacturer=as_word(item.get("creator")) or None,
                    license=as_word(item.get("license")) or None,
                    width_m=width,
                    depth_m=depth,
                    height_m=height,
                )
                rows[model_id] = Model(row_id, (width, depth, height))
            models[str(item.get("key"))] = rows[model_id]
    return models


# -- an object from a recipe -----------------------------------------------------------------------------------------------


def form_type_of(recipe: Mapping[str, Any]) -> str:
    """The type of a recipe as one word. A recipe with no readable type is a box."""
    word = re.sub(r"[^a-z0-9]+", "_", str(recipe.get("kind") or "").lower()).strip("_")
    return word if re.match(r"[a-z]", word) else "box"


def add_object(
    run: Run,
    recipe: Mapping[str, Any],
    record: Mapping[str, Any],
    *,
    models: Mapping[str, Model] | None = None,
    at_ms: int | None = None,
    **values: Any,
) -> int:
    """Creates an object with the form that a recipe gives. `record` has its ids in the shared library."""
    settings, form_type = dict(as_dict(recipe, "params")), form_type_of(recipe)
    size = {part: as_size(recipe.get(part)) for part in ("width_m", "depth_m", "height_m")}
    model = (models or {}).get(str(settings.get("model")))
    if model is not None:
        del settings["model"]
        if all(abs((mine or 0) - its) < 0.001 for mine, its in zip(size.values(), model.size_m, strict=True)):
            size = dict.fromkeys(size)
    if form_type == "stairs":
        settings = {key: value for key, value in settings.items() if key not in STAIRS_SETTINGS}
    shared, sent = str(record.get("library_id") or "") or None, str(record.get("submission_id") or "") or None
    if sent and run.db.execute("SELECT 1 FROM house_object WHERE shared_library_submission_id = ?", (sent,)).fetchone():
        sent = None
    method = values.pop("creation_method", "shared_library" if shared else "editor")
    details = as_dict(recipe, "details")
    object_id = run.add(
        "house_object",
        at_ms=at_ms,
        creation_method=method,
        form_type=form_type,
        furniture_model_id=model.id if model is not None else None,
        parameters=json.dumps(settings) if settings else None,
        details=json.dumps(details) if details else None,
        shared_library_item_id=shared if method == "shared_library" else None,
        shared_library_submission_id=sent,
        **size,
        **values,
    )
    for position, color in enumerate(as_list(recipe, "colors")[:MOST_COLORS]):
        add_color(run, object_id, position, color)
    return object_id


def add_color(run: Run, object_id: int, position: int, color: Any) -> None:
    found = as_color(color)
    if found is not None:
        run.add("house_object_color", house_object_id=object_id, color_position=position, color=found)


# -- a piece of furniture --------------------------------------------------------------------------------------------------


def _add_piece(run: Run, models: Mapping[str, Model], key: str, stored: Mapping[str, Any]) -> Piece | None:
    recipe, name = as_dict(stored, "recipe"), str(stored.get("label") or "").strip() or None
    floor = run.house.floor_key(stored.get("floor_id"))
    x, y, z = as_number(stored.get("x_m")), as_number(stored.get("y_m")), as_z(stored.get("z_m"))
    width, depth = (as_number(recipe.get(part)) or 0 for part in ("width_m", "depth_m"))
    if floor is None or x is None or y is None or width <= 0 or depth <= 0:
        reason = "piece_on_no_floor" if floor is None else "piece_not_readable"
        run.notes.add(HOUSE3D, "piece", reason, key, name=name, old_value=stored.get("floor_id"))
        return None
    if form_type_of(recipe) == "model" and str(as_dict(recipe, "params").get("model")) not in models:
        run.notes.add(
            HOUSE3D, "piece", "model_not_found", key, name=name, old_value=as_dict(recipe, "params").get("model")
        )
    entity = str(stored["entity_id"]) if stored.get("entity_id") else None
    is_stairs, rotation = form_type_of(recipe) == "stairs", as_number(stored.get("rotation")) or 0.0
    stairs = _stairs(run, floor, as_dict(recipe, "params")) if is_stairs else {}
    # Stairs that lead to a floor go up to it. A scan with no height guessed one.
    has_no_height = stairs.get("to_floor_id") is not None or stored.get("height_guessed") is True
    object_id = add_object(
        run,
        {**recipe, "height_m": None} if has_no_height else recipe,
        stored,
        models=models,
        at_ms=time_ms(stored.get("updated_at")),
        creation_method=CREATION_METHODS.get(str(stored.get("origin")), "editor"),
        name=name,
        entity_id=run.entity(entity) if entity else None,
        floor_id=run.house.floors[floor],
        placed_x_m=x,
        placed_y_m=y,
        placed_z_m=z or 0.0,
        placed_rotation_degrees=rotation,
    )
    if is_stairs:
        run.add("house_object_stairs", house_object_id=object_id, **stairs)
    return Piece(object_id, floor, x, y, z or 0.0, rotation, entity)


def _stairs(run: Run, floor: str, settings: Mapping[str, Any]) -> dict[str, Any]:
    """What only stairs have. The inner side of stairs with a turn is the side to which they turn."""
    shape, style = _word(settings.get("shape")) or "straight", _word(settings.get("style")) or "closed"
    turn = "right" if settings.get("turn") == "right" else "left"
    rail, rail_style = settings.get("rail"), settings.get("rail_style")
    if rail in (None, "auto"):
        rail, rail_style = _usual_railing(shape, style)
    other = "left" if turn == "right" else "right"
    sides = {"both": "both", "inner": turn, "outer": other}.get(str(rail))
    return {
        "to_floor_id": _upper_floor(run, floor, settings.get("to_floor")),
        "stairs_shape": shape,
        "stairs_style": None if style == "closed" else style,
        "turn_direction": None if shape == "straight" else turn,
        "railing_sides": sides,
        "railing_style": RAILING_STYLES.get(str(rail_style)) if sides else None,
    }


def _word(text: Any) -> str | None:
    return text if isinstance(text, str) and re.fullmatch(r"[a-z][a-z0-9_]*", text) else None


def _usual_railing(shape: str, style: str) -> tuple[str, str]:
    """The railing that the old 3D house drew on stairs with no choice."""
    if shape == "straight" or style == "floating":
        return "both", "single_bar" if style == "closed" else "balustrade"
    return ("outer", "single_bar") if style == "closed" and shape in ("l", "u") else ("inner", "balustrade")


def _upper_floor(run: Run, floor: str, stored: Any) -> int | None:
    """The floor to which stairs lead. Stairs with no such floor led to the next one up."""
    surfaces = run.house.surfaces_m
    above = [key for key in surfaces if surfaces[key] > surfaces[floor]]
    key = run.house.floor_key(stored) if stored else min(above, key=surfaces.__getitem__, default=None)
    return run.house.floors[key] if key is not None and key != floor else None


# -- the furniture of a room scan ------------------------------------------------------------------------------------------


def _answer_suggestions(run: Run, kept: list[tuple[Piece, str]]) -> None:
    """A scan's file still proposes each piece that a person kept from it. The place of a piece says which one it is."""
    keys = {floorplan_id: key for key, floorplan_id in run.house.floorplans.items()}
    for suggestion_id, floorplan_id, x, y, form_type in run.db.execute(
        "SELECT id, floorplan_id, x_fraction, y_fraction, form_type FROM floorplan_suggestion"
        " WHERE suggestion_type = 'furniture' ORDER BY id"
    ).fetchall():
        placement = run.house.placements[keys[floorplan_id]]
        place = placement.place(x, y)
        for piece, piece_type in kept:
            is_near = math.dist((piece.x_m, piece.y_m), place) <= SAME_PLACE_M
            if piece.floor == placement.floor and piece_type == form_type and is_near:
                run.db.execute(
                    "UPDATE floorplan_suggestion SET house_object_id = ?, answer = 'new' WHERE id = ?",
                    (piece.object_id, suggestion_id),
                )
                break
