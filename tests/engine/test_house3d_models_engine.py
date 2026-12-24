# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's two commands of the furniture model libraries (house3d_models.py), and the bridge's part of the module.

Three cases are ports of legacy cases. The legacy case of the action padspan_ha.models_import runs here on the command
`padspan_ha/house3d_models_import`, which the bridge sends from that action. The legacy case of the catalog runs here on
the command `padspan_ha/house3d_models`. The legacy case of the models that a 3D file names runs here on the engine's
`models_for`. Each other case is new, for what the engine form adds: the refusals of the import with nothing written,
the dry run as the default, a config folder that the bridge did not name yet, the row of the new command, and the text
of the bridge's file. A command case runs the command through `commands.run`.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from padspan_engine import commands
from padspan_engine import house3d_models as HM
from padspan_engine.command_registry import INVALID
from padspan_engine.context import Engine
from padspan_engine.storage import db
from tests.engine.test_house3d_models import _sh3f

REPO = Path(__file__).resolve().parents[2]
BRIDGE_FILE = REPO / "custom_components" / "padspan_ha" / "house3d_models.py"
ADDED = REPO / "tools" / "conversion" / "tables" / "commands-added.json"
CATALOG_COMMAND = "padspan_ha/house3d_models"
ARCHIVE = "padspan_ha/import/Test Lib.sh3f"


@pytest.fixture
def engine(tmp_path):
    """An engine with a data folder and a config folder. The config folder holds one library archive."""
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    made = Engine(database=connection, data_dir=tmp_path / "data", config_dir=tmp_path / "config")
    (tmp_path / "config" / "padspan_ha" / "import").mkdir(parents=True)
    _sh3f(tmp_path / "config" / ARCHIVE)
    yield made
    connection.close()


def _models(engine: Engine) -> Path:
    return engine.config_dir / "padspan_ha" / "models"


async def _refused(engine: Engine, data: dict, sentence: str) -> None:
    """The import refuses the data with the code of a field fault, and the models folder stays absent."""
    reply = await commands.run(engine, HM.IMPORT, data)
    assert not reply.ok and reply.code == INVALID, (reply.code, reply.error)
    assert sentence in reply.error, reply.error
    assert not _models(engine).exists()


# ── The ported cases ────────────────────────────────────────────────────────

async def test_the_import_takes_a_file_under_the_config_folder_and_runs_dry_by_default(engine) -> None:
    """The port of the legacy case of the action padspan_ha.models_import."""
    data = {"file": ARCHIVE, "dry_run": True}
    reply = await commands.run(engine, HM.IMPORT, data)
    assert reply.ok, reply.error
    dry = reply.result
    assert dry["dry_run"] is True and dry["library"] == "Test-Lib" and dry["pieces"] == 2
    assert not _models(engine).exists()
    data["dry_run"] = False
    reply = await commands.run(engine, HM.IMPORT, data)
    assert reply.ok, reply.error
    done = reply.result
    assert done["dry_run"] is False and (_models(engine) / "Test-Lib" / "catalog.json").is_file()
    data.update(file="../outside.sh3f")
    reply = await commands.run(engine, HM.IMPORT, data)
    assert not reply.ok and "no file of that name" in reply.error


async def test_the_catalog_command_lists_each_library_with_the_files_url(engine, tmp_path) -> None:
    """The port of the legacy case of the catalog."""
    HM.write_library(_models(engine), _sh3f(tmp_path / "t.sh3f"), "TestLib")
    reply = await commands.run(engine, CATALOG_COMMAND, {})
    assert reply.ok, reply.error
    out = reply.result
    assert out["url"] == HM.MODELS_URL and [lib["library"] for lib in out["libraries"]] == ["TestLib"]
    assert out["libraries"][0]["items"][0]["key"] == "TestLib/1"


def test_the_3d_file_gets_the_entries_of_the_models_its_pieces_name(tmp_path) -> None:
    """house3d_get hands Live Aboard the catalog entry of each model a piece of kind model names, and nothing else:
    an unknown key, a piece of another kind and a library that is not there are left out."""
    HM.write_library(tmp_path / "padspan_ha" / "models", _sh3f(tmp_path / "t.sh3f"), "TestLib")
    data = {"pieces": {
        "fur_00000001": {"recipe": {"kind": "model", "params": {"model": "TestLib/1"}}},
        "fur_00000002": {"recipe": {"kind": "model", "params": {"model": "TestLib/9"}}},
        "fur_00000003": {"recipe": {"kind": "sofa", "params": {"model": "TestLib/2"}}},
        "fur_00000004": {"recipe": {"kind": "model", "params": {"model": "Gone/1"}}},
        "fur_00000005": {"recipe": {"kind": "model", "params": {"model": "../x/1"}}},
    }}
    out = HM.models_for(str(tmp_path), data)
    assert out["url"] == HM.MODELS_URL and set(out["items"]) == {"TestLib/1"}
    it = out["items"]["TestLib/1"]
    assert it["model"] == "fridge/fridge.obj" and it["width_m"] == 0.764 and len(it["rotation"]) == 9
    assert it["license"] == "CC-0" and "icon" not in it
    assert HM.models_for(str(tmp_path), {"pieces": {}}) == {"url": HM.MODELS_URL, "items": {}}
    assert HM.models_for(str(tmp_path), None)["items"] == {}


# ── The refusals of the import ──────────────────────────────────────────────

async def test_the_import_refuses_a_command_with_no_file(engine) -> None:
    await _refused(engine, {"dry_run": False}, "the command needs the field file")


async def test_the_import_refuses_a_file_outside_the_config_folder(engine, tmp_path) -> None:
    outside = _sh3f(tmp_path / "outside.sh3f")
    await _refused(engine, {"file": "../outside.sh3f", "dry_run": False}, "no file of that name under the config folder")
    await _refused(engine, {"file": str(outside), "dry_run": False}, "no file of that name under the config folder")
    await _refused(engine, {"file": "padspan_ha/import/absent.sh3f", "dry_run": False}, "no file of that name")


async def test_the_import_refuses_an_archive_over_the_size_limit(engine, monkeypatch) -> None:
    monkeypatch.setattr(HM, "MAX_ARCHIVE_BYTES", 10)
    await _refused(engine, {"file": ARCHIVE, "dry_run": False}, "the archive is larger than")
    await _refused(engine, {"file": ARCHIVE}, "the archive is larger than")


async def test_the_import_refuses_a_file_that_is_no_library(engine) -> None:
    (engine.config_dir / "padspan_ha" / "import" / "bad.sh3f").write_bytes(b"not a zip")
    await _refused(engine, {"file": "padspan_ha/import/bad.sh3f", "dry_run": False}, "not a zip archive")
    await _refused(engine, {"file": "padspan_ha/import/bad.sh3f"}, "not a zip archive")


async def test_the_import_refuses_a_library_over_its_limits_in_the_dry_run_and_in_the_write(engine, monkeypatch) -> None:
    monkeypatch.setattr(HM, "MAX_FILE_BYTES", 40)
    await _refused(engine, {"file": ARCHIVE}, "larger than")
    await _refused(engine, {"file": ARCHIVE, "dry_run": False}, "larger than")
    monkeypatch.setattr(HM, "MAX_FILE_BYTES", 10_000)
    monkeypatch.setattr(HM, "MAX_LIBRARY_BYTES", 50)
    await _refused(engine, {"file": ARCHIVE}, "together")
    await _refused(engine, {"file": ARCHIVE, "dry_run": False}, "together")


async def test_the_import_refuses_a_dry_run_field_that_is_no_boolean(engine) -> None:
    await _refused(engine, {"file": ARCHIVE, "dry_run": "no"}, "the command needs the field dry_run")


# ── The dry run, the write and a second import ──────────────────────────────

async def test_a_dry_run_is_the_default_and_a_false_dry_run_writes(engine) -> None:
    reply = await commands.run(engine, HM.IMPORT, {"file": ARCHIVE})
    assert reply.ok and reply.result["dry_run"] is True and reply.result["files"] == 5
    assert not _models(engine).exists()
    reply = await commands.run(engine, HM.IMPORT, {"file": ARCHIVE, "dry_run": False})
    assert reply.ok and reply.result["dry_run"] is False
    assert (_models(engine) / "Test-Lib" / "fridge" / "fridge.obj").read_bytes().startswith(b"mtllib")


async def test_the_library_field_names_the_library(engine) -> None:
    reply = await commands.run(engine, HM.IMPORT, {"file": ARCHIVE, "library": "Kitchen set", "dry_run": False})
    assert reply.ok and reply.result["library"] == "Kitchen-set"
    assert (_models(engine) / "Kitchen-set" / "catalog.json").is_file()


async def test_a_second_import_replaces_the_library(engine) -> None:
    first = await commands.run(engine, HM.IMPORT, {"file": ARCHIVE, "dry_run": False})
    assert first.ok
    (_models(engine) / "Test-Lib" / "stale.obj").write_bytes(b"old")
    _sh3f(engine.config_dir / ARCHIVE, extra={"chair/chair.obj": b"v 9 9 9\n"})
    second = await commands.run(engine, HM.IMPORT, {"file": ARCHIVE, "dry_run": False})
    assert second.ok
    assert not (_models(engine) / "Test-Lib" / "stale.obj").exists()
    assert (_models(engine) / "Test-Lib" / "chair" / "chair.obj").read_bytes() == b"v 9 9 9\n"
    assert [lib["library"] for lib in HM.read_catalogs(_models(engine))] == ["Test-Lib"]


# ── An engine with no config folder ─────────────────────────────────────────

async def test_both_commands_use_the_data_folder_when_the_engine_has_no_config_folder(tmp_path) -> None:
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    try:
        made = Engine(database=connection, data_dir=tmp_path / "data", config_dir=None)
        reply = await commands.run(made, CATALOG_COMMAND, {})
        assert reply.ok and reply.result == {"url": HM.MODELS_URL, "libraries": []}
        (tmp_path / "data" / "padspan_ha" / "import").mkdir(parents=True)
        _sh3f(tmp_path / "data" / ARCHIVE)
        reply = await commands.run(made, HM.IMPORT, {"file": ARCHIVE, "dry_run": False})
        assert reply.ok, reply.error
        assert (tmp_path / "data" / "padspan_ha" / "models" / "Test-Lib" / "catalog.json").is_file()
        reply = await commands.run(made, CATALOG_COMMAND, {})
        assert reply.ok and [lib["library"] for lib in reply.result["libraries"]] == ["Test-Lib"]
    finally:
        connection.close()


# ── The row of the new command, and the bridge's part ───────────────────────

async def test_the_row_of_the_import_command_names_its_fields_and_its_result(engine) -> None:
    rows = {row["type"]: row for row in json.loads(ADDED.read_text(encoding="utf-8"))["commands"]}
    row = rows[HM.IMPORT]
    assert row["sender"] == "bridge" and "admin" not in row and row["module"] == "house3d_models.py"
    assert "padspan_ha.models_import" in row["when"]
    assert set(row["fields"]) == {"file", "library", "dry_run"}
    assert row["fields"]["file"]["required"] is True and row["fields"]["dry_run"]["default"] is True
    reply = await commands.run(engine, HM.IMPORT, {"file": ARCHIVE})
    assert reply.ok and set(reply.result) == set(row["result"])


def _bridge() -> ast.Module:
    return ast.parse(BRIDGE_FILE.read_text(encoding="utf-8"))


def _function(tree: ast.AST, name: str) -> ast.AST:
    return next(node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == name)


def test_the_bridge_s_action_sends_the_import_command_with_the_action_s_fields() -> None:
    tree = _bridge()
    calls = [node for node in ast.walk(_function(tree, "_import")) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name) and node.func.id == "send"]
    assert len(calls) == 1 and isinstance(calls[0].args[1], ast.Name) and calls[0].args[1].id == "IMPORT"
    fields = next(node for node in tree.body if isinstance(node, ast.Assign)
                  and node.targets[0].id == "MODELS_IMPORT_FIELDS").value
    assert [key.args[0].value for key in fields.keys] == ["file", "library", "dry_run"]
    assert [kw.value.value for kw in fields.keys[2].keywords if kw.arg == "default"] == [True]


def test_the_bridge_s_websocket_handler_forwards_the_catalog_command() -> None:
    handler = _function(_bridge(), "ws_house3d_models")
    body = [node for node in handler.body if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))]
    assert len(body) == 1 and ast.unparse(body[0]) == "await forward(hass, connection, msg)"


def test_the_bridge_s_file_holds_no_rule_of_a_library() -> None:
    tree = _bridge()
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    names |= {alias.asname or alias.name for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
              for alias in node.names}
    rules = {"read_library", "write_library", "_check_limits", "_report", "library_id", "safe_member",
             "parse_properties", "read_catalogs", "catalogs_reply", "resolve_config_file", "PlanError", "ModelError",
             "MAX_ARCHIVE_BYTES", "MAX_FILE_BYTES", "MAX_LIBRARY_BYTES", "zipfile", "shutil"}
    assert not names & rules, sorted(names & rules)
    engine_names = {alias.name for node in tree.body if isinstance(node, ast.ImportFrom)
                    and node.module == "engine.padspan_engine.house3d_models" for alias in node.names}
    assert engine_names == {"IMPORT", "MODELS_URL", "models_dir", "models_for"}
