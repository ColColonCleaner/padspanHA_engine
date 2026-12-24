# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Sweet Home 3D furniture libraries for Live Aboard (Projects T0389 A225): padspan_ha.models_import and the catalog.

A Sweet Home 3D furniture library (`.sh3f`) is a zip archive. Its `PluginFurnitureCatalog.properties` lists each piece
under keys `<field>#<n>`: `id`, `name`, `category`, `creator`, `license`, `model` (the OBJ file's path in the archive),
`icon`, `width`, `depth` and `height` in cm, and `modelRotation` (a 3x3 matrix, nine numbers by rows, which turns the
model before it is scaled to its box). The archive holds each piece's OBJ model, its MTL materials and their pictures.

The import writes the OBJ, MTL and picture files under the config folder's `padspan_ha/models/<library>/`, at their
paths in the archive, so a model's own relative references to its materials and pictures resolve, and a
`catalog.json` there with each piece. It takes no other file: no path that leaves the folder, no other file type, and
nothing over its size limits. A new import of a library replaces its folder whole. The integration serves the models
folder at MODELS_URL, for Live Aboard to fetch a model, its materials and its pictures. A dry run reads the archive and
counts, and writes nothing.

This file is the engine's part of the legacy module `house3d_models.py`. The model libraries are the engine's data, so
each rule above is here, with two commands. `padspan_ha/house3d_models` gives each library's catalog to a client.
`padspan_ha/house3d_models_import` runs the import, and only the bridge sends it: the action padspan_ha.models_import
is Home Assistant's, so the legacy file of the same name keeps the action, its schema and its access rule, and it
serves the models folder (tools/conversion/tables/commands-added.json). An engine with no config folder, such as a
replay, keeps the models folder under its own data folder, as maps_store.py keeps the map images.
"""

from __future__ import annotations

import json
import posixpath
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any

from .command_registry import INVALID, CommandError, command, field_of
from .context import Engine
from .house_import import PlanError, resolve_config_file

MODELS_DIR = ("padspan_ha", "models")
MODELS_URL = "/padspan_ha_models"
CATALOG_NAME = "PluginFurnitureCatalog.properties"
# The files that a model needs: its geometry, its materials and their pictures.
FILE_TYPES = frozenset((".obj", ".mtl", ".png", ".jpg", ".jpeg", ".gif", ".bmp"))
MAX_FILE_BYTES = 40 * 1024 * 1024
MAX_LIBRARY_BYTES = 400 * 1024 * 1024
MAX_PIECES = 5000
MAX_ARCHIVE_BYTES = 500 * 1024 * 1024
TEXT_MAX = 200
IDENTITY = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
_ESCAPES = {"t": "\t", "n": "\n", "r": "\r", "f": "\f"}


class ModelError(ValueError):
    """A library cannot be imported as it is: its message says why."""


def parse_properties(text: str) -> dict[str, str]:
    """A Java .properties file's keys and values: comments (# and !), `=`, `:` or a space between key and value,
    a line that ends in a backslash continued on the next, and the escapes, \\uXXXX included."""
    lines, buf = [], ""
    for raw in text.splitlines():
        line = raw.lstrip() if buf else raw.strip()
        if not buf and (not line or line[0] in "#!"):
            continue
        tail = len(line) - len(line.rstrip("\\"))
        if tail % 2:
            buf += line[:-1]
            continue
        lines.append(buf + line)
        buf = ""
    if buf:
        lines.append(buf)
    out: dict[str, str] = {}
    for line in lines:
        key, i = [], 0
        while i < len(line) and line[i] not in "=: \t":
            if line[i] == "\\" and i + 1 < len(line):
                key.append(line[i:i + 2])
                i += 2
                continue
            key.append(line[i])
            i += 1
        rest = line[i:].lstrip(" \t")
        if rest[:1] in ("=", ":"):
            rest = rest[1:].lstrip(" \t")
        out[_unescape("".join(key))] = _unescape(rest)
    return out


def _unescape(s: str) -> str:
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c != "\\" or i + 1 >= len(s):
            out.append(c)
            i += 1
            continue
        n = s[i + 1]
        if n == "u" and re.fullmatch(r"[0-9a-fA-F]{4}", s[i + 2:i + 6] or ""):
            out.append(chr(int(s[i + 2:i + 6], 16)))
            i += 6
            continue
        out.append(_ESCAPES.get(n, n))
        i += 2
    return "".join(out)


def safe_member(name: str) -> str | None:
    """The archive member's path as the import writes it, or None when it is refused: a path that is absolute, holds a
    backslash or a drive, leaves its folder, or names a file of another type."""
    if not name or name.endswith("/") or "\\" in name or name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        return None
    norm = posixpath.normpath(name)
    if norm.startswith("../") or norm == ".." or norm.startswith("/") or "/../" in f"/{norm}/":
        return None
    if posixpath.splitext(norm)[1].lower() not in FILE_TYPES:
        return None
    return norm


def library_id(name: str) -> str:
    """A library's folder name: letters, digits, _ and -, at most 48."""
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", str(name or "")).strip("-_")
    s = re.sub(r"-{2,}", "-", s)[:48].strip("-_")
    if not s:
        raise ModelError(f"{name!r}: a library's name needs a letter or a digit")
    return s


def _text(v: Any) -> str | None:
    v = str(v).strip() if v is not None else ""
    return v[:TEXT_MAX] or None


def _cm(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f / 100.0, 4) if 0 < f <= 2000 else None


def _rotation(v: Any) -> list[float]:
    try:
        nums = [float(x) for x in str(v).split()]
    except ValueError:
        return list(IDENTITY)
    return nums if len(nums) == 9 and all(abs(x) <= 1.0001 for x in nums) else list(IDENTITY)


def read_library(path: Path, library: str) -> dict[str, Any]:
    """The library's catalog and the files the import takes, read from the archive. Writes nothing."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as err:
        raise ModelError(f"{Path(path).name}: not a zip archive, as a Sweet Home 3D library is") from err
    with z:
        infos = {i.filename: i for i in z.infolist()}
        cat = next((n for n in infos if posixpath.basename(n) == CATALOG_NAME), None)
        if cat is None:
            raise ModelError(f"{Path(path).name}: no {CATALOG_NAME} in the archive")
        props = parse_properties(z.read(cat).decode("latin-1"))
        files: dict[str, int] = {}
        refused: list[str] = []
        for name, info in infos.items():
            if info.is_dir():
                continue
            safe = safe_member(name)
            if safe is None:
                refused.append(name)
                continue
            files[safe] = info.file_size
        numbers = sorted({int(k.split("#", 1)[1]) for k in props if re.fullmatch(r"[A-Za-z]+#\d+", k)})
        items, left_out = [], {}
        for n in numbers[:MAX_PIECES]:
            g = lambda f, n=n: props.get(f"{f}#{n}")  # noqa: E731
            pid = _text(g("id")) or f"#{n}"
            raw_model = (g("model") or "").lstrip("/")
            model = safe_member(raw_model) if raw_model else None
            size = [_cm(g(k)) for k in ("width", "depth", "height")]
            if model is None:
                left_out[pid] = "its model path is refused" if raw_model else "it names no model"
                continue
            if model not in files:
                left_out[pid] = "its model is not in the archive"
                continue
            if None in size:
                left_out[pid] = "its size is missing or out of range"
                continue
            icon = safe_member((g("icon") or "").lstrip("/"))
            items.append({"key": f"{library}/{n}", "id": pid, "name": _text(g("name")) or pid,
                          "category": _text(g("category")), "creator": _text(g("creator")),
                          "license": _text(g("license")), "model": model, "icon": icon if icon in files else None,
                          "width_m": size[0], "depth_m": size[1], "height_m": size[2],
                          "rotation": _rotation(g("modelRotation")),
                          "door_or_window": str(g("doorOrWindow") or "").strip().lower() == "true"})
    return {"library": library, "name": _text(props.get("name")), "items": items, "left_out": left_out,
            "files": files, "bytes": sum(files.values()), "refused": sorted(refused)}


def _check_limits(info: dict[str, Any]) -> None:
    for name, size in info["files"].items():
        if size > MAX_FILE_BYTES:
            raise ModelError(f"{name}: larger than {MAX_FILE_BYTES // (1024 * 1024)} MB")
    if info["bytes"] > MAX_LIBRARY_BYTES:
        raise ModelError(f"the library's files are larger than {MAX_LIBRARY_BYTES // (1024 * 1024)} MB together")


def _report(info: dict[str, Any], dry_run: bool) -> dict[str, Any]:
    return {"dry_run": dry_run, "library": info["library"], "pieces": len(info["items"]), "files": len(info["files"]),
            "bytes": info["bytes"], "left_out": info["left_out"], "refused": info["refused"]}


def write_library(models: Path, path: Path, library: str) -> dict[str, Any]:
    """Write the library's files and catalog.json under models/<library>/, in place of any earlier import."""
    info = read_library(path, library)
    _check_limits(info)
    models = Path(models)
    part, final = models / f".{library}.part", models / library
    if part.exists():
        shutil.rmtree(part)
    part.mkdir(parents=True)
    try:
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                safe = safe_member(name)
                if safe is None or safe not in info["files"]:
                    continue
                dest = (part / safe).resolve()
                if part.resolve() not in dest.parents:
                    raise ModelError(f"{name}: leaves the library's folder")
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(name) as src, open(dest, "wb") as out:
                    shutil.copyfileobj(src, out)
        catalog = {"library": library, "name": info["name"], "items": info["items"]}
        (part / "catalog.json").write_text(json.dumps(catalog, indent=1), encoding="utf-8")
        if final.exists():
            shutil.rmtree(final)
        part.rename(final)
    except BaseException:
        shutil.rmtree(part, ignore_errors=True)
        raise
    return _report(info, False)


def read_catalogs(models: Path) -> list[dict[str, Any]]:
    """Each imported library's catalog, by its folder's name."""
    out = []
    models = Path(models)
    if not models.is_dir():
        return out
    for d in sorted(p for p in models.iterdir() if p.is_dir() and not p.name.startswith(".")):
        try:
            cat = json.loads((d / "catalog.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(cat, dict) and isinstance(cat.get("items"), list):
            out.append(cat)
    return out


MODEL_KIND = "model"
_ITEM_KEYS = ("model", "rotation", "width_m", "depth_m", "height_m", "name", "creator", "license")


def models_for(config_dir: str, data: Any) -> dict[str, Any]:
    """The catalog entries of the models that a 3D file's pieces of kind `model` name (params.model,
    `<library>/<n>`), with the URL their files are served at: what Live Aboard needs to fetch and fit each one."""
    pieces = data.get("pieces") if isinstance(data, dict) and isinstance(data.get("pieces"), dict) else {}
    keys = set()
    for p in pieces.values():
        r = p.get("recipe") if isinstance(p, dict) else None
        if isinstance(r, dict) and r.get("kind") == MODEL_KIND and isinstance(r.get("params"), dict):
            key = r["params"].get("model")
            if isinstance(key, str) and "/" in key:
                keys.add(key)
    items: dict[str, Any] = {}
    folder = models_dir(config_dir)
    for lib in sorted({k.split("/", 1)[0] for k in keys}):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", lib):
            continue
        try:
            cat = json.loads((folder / lib / "catalog.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for item in cat.get("items") or [] if isinstance(cat, dict) else []:
            if isinstance(item, dict) and item.get("key") in keys:
                items[item["key"]] = {k: item.get(k) for k in _ITEM_KEYS}
    return {"url": MODELS_URL, "items": items}


def models_dir(config_dir: str) -> Path:
    return Path(config_dir).joinpath(*MODELS_DIR)


def catalogs_reply(config_dir: str) -> dict[str, Any]:
    """What the catalog command answers: where the files are served, and each library's catalog."""
    return {"url": MODELS_URL, "libraries": read_catalogs(models_dir(config_dir))}


# ── The engine's two commands ─────────────────────────────────────────────────
IMPORT = "padspan_ha/house3d_models_import"


def _config_dir(engine: Engine) -> Path:
    """Home Assistant's config folder, which holds the models folder. An engine with no config folder keeps the
    models folder under its own data folder (maps_store.py, _base_dir)."""
    return Path(engine.config_dir) if engine.config_dir is not None else Path(engine.data_dir)


@command("padspan_ha/house3d_models")
async def house3d_models(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Each imported library's catalog, and the URL its files are served at."""
    return await engine.async_add_executor_job(catalogs_reply, _config_dir(engine))


@command(IMPORT)
async def house3d_models_import(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """The import of one library from an archive under the config folder, or its dry run. The bridge sends it from
    the action padspan_ha.models_import after the action's access rule. A dry run is the default. The result is the
    import's report."""
    rel = field_of(msg, "file")
    name = field_of(msg, "library") if msg.get("library") is not None else None
    dry_run = field_of(msg, "dry_run", bool) if "dry_run" in msg else True
    config_dir = _config_dir(engine)
    try:
        path = resolve_config_file(config_dir, rel)
        if path.stat().st_size > MAX_ARCHIVE_BYTES:
            raise ModelError(f"the archive is larger than {MAX_ARCHIVE_BYTES // (1024 * 1024)} MB")
        library = library_id(name or path.stem)
        if dry_run:
            info = await engine.async_add_executor_job(read_library, path, library)
            _check_limits(info)
            return _report(info, True)
        return await engine.async_add_executor_job(write_library, models_dir(config_dir), path, library)
    except (PlanError, ModelError) as err:
        raise CommandError(INVALID, str(err)) from None
